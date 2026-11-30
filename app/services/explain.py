from __future__ import annotations

import json
import logging
import re
from typing import Any

from app.clients.cloudflare import CloudflareAIClient
from app.schemas import EvidenceQuote, ExplanationResult, RecommendationResult

logger = logging.getLogger(__name__)


def _pct(prob: float | None) -> str:
    if prob is None:
        return "?"
    return f"{int(round(prob * 100))}%"


def build_rule_based_reasons(
    *,
    recommendation: RecommendationResult,
    answers: dict[str, Any],
    skill_meta: dict[str, str],
    lang: str = "id",
) -> ExplanationResult:
    strengths: list[str] = []
    gaps: list[str] = []
    risks: list[str] = []

    id_lang = (lang or "id").lower().startswith("id")

    for qid, skill in skill_meta.items():
        ans = answers.get(qid) or {}
        prob = ans.get("probability")
        sid = qid.replace("skill_", "", 1)
        ev_exp = (answers.get(f"ev_{sid}_experience") or {}).get("probability")
        ev_proj = (answers.get(f"ev_{sid}_project") or {}).get("probability")
        ev_cert = (answers.get(f"ev_{sid}_cert") or {}).get("probability")

        sources: list[str] = []
        if isinstance(ev_exp, (int, float)) and ev_exp >= 0.55:
            sources.append("pengalaman kerja" if id_lang else "work experience")
        if isinstance(ev_proj, (int, float)) and ev_proj >= 0.55:
            sources.append("proyek" if id_lang else "projects")
        if isinstance(ev_cert, (int, float)) and ev_cert >= 0.55:
            sources.append("sertifikat" if id_lang else "certificate")

        if prob is None:
            continue
        if prob >= 0.75:
            label = "kuat" if id_lang else "strong"
            reason = f"{skill}: {label} ({_pct(prob)})"
            if sources:
                join = " dan " if id_lang else " and "
                reason += (
                    f" - muncul di {join.join(sources)}"
                    if id_lang
                    else f" - appears in {join.join(sources)}"
                )
            strengths.append(reason)
        elif prob >= 0.45:
            label = "sedang" if id_lang else "moderate"
            reason = f"{skill}: {label} ({_pct(prob)})"
            if sources:
                join = " dan " if id_lang else " and "
                reason += (
                    f" - indikasi di {join.join(sources)}"
                    if id_lang
                    else f" - indicated in {join.join(sources)}"
                )
            else:
                reason += (
                    " - bukti terbatas"
                    if id_lang
                    else " - limited evidence"
                )
            gaps.append(reason) if prob < 0.6 else strengths.append(reason)
        else:
            label = "tidak ditemukan bukti" if id_lang else "no clear evidence"
            gaps.append(f"{skill}: {label} ({_pct(prob)})")

    meets = (answers.get("meets_min_experience") or {}).get("probability")
    if isinstance(meets, (int, float)) and meets < 0.45:
        risks.append(
            f"Kemungkinan di bawah syarat pengalaman minimum (p={meets:.2f})"
            if id_lang
            else f"Likely below minimum experience requirement (p={meets:.2f})"
        )
    elif isinstance(meets, (int, float)) and meets >= 0.7:
        strengths.append(
            f"Memenuhi syarat pengalaman (p={meets:.2f})"
            if id_lang
            else f"Meets experience requirement (p={meets:.2f})"
        )

    edu = (answers.get("relevant_education") or {}).get("probability")
    if isinstance(edu, (int, float)) and edu < 0.4:
        risks.append(
            f"Pendidikan kurang relevan (p={edu:.2f})"
            if id_lang
            else f"Education may be less relevant (p={edu:.2f})"
        )

    urgent = (answers.get("urgent") or {}).get("probability")
    if isinstance(urgent, (int, float)) and urgent >= 0.6:
        risks.append(
            f"Memo terdeteksi urgent (p={urgent:.2f})"
            if id_lang
            else f"Memo flagged as urgent (p={urgent:.2f})"
        )

    deadline = (answers.get("ev_deadline_mentioned") or {}).get("probability")
    if isinstance(deadline, (int, float)) and deadline >= 0.55:
        risks.append(
            f"Ada indikasi deadline (p={deadline:.2f})"
            if id_lang
            else f"Deadline appears mentioned (p={deadline:.2f})"
        )

    decision = recommendation.decision or "unknown"
    if id_lang:
        summary = (
            f"Rekomendasi: {decision}. "
            f"Kekuatan: {len(strengths)}, gap: {len(gaps)}, risiko: {len(risks)}."
        )
    else:
        summary = (
            f"Recommendation: {decision}. "
            f"Strengths: {len(strengths)}, gaps: {len(gaps)}, risks: {len(risks)}."
        )

    return ExplanationResult(
        summary=summary,
        strengths=strengths,
        gaps=gaps,
        risks=risks,
        evidence=[],
    )


def verify_quotes(
    quotes: list[str],
    ocr_text: str,
    pages: list[tuple[int, str]] | None = None,
) -> list[EvidenceQuote]:
    verified: list[EvidenceQuote] = []
    haystack = ocr_text or ""
    haystack_fold = haystack.casefold()
    for quote in quotes:
        q = (quote or "").strip()
        if len(q) < 8:
            continue
        idx = haystack_fold.find(q.casefold())
        if idx < 0:
            # try loosened whitespace
            pattern = re.escape(q)
            pattern = re.sub(r"\\\s+", r"\\s+", pattern)
            match = re.search(pattern, haystack, flags=re.IGNORECASE)
            if not match:
                continue
            idx = match.start()
        page_no = None
        if pages:
            # find which page contains the quote
            for page_idx, page_md in pages:
                if q.casefold() in (page_md or "").casefold():
                    page_no = page_idx
                    break
        verified.append(EvidenceQuote(quote=q, page=page_no))
    return verified


class ExplanationService:
    def __init__(self, client: CloudflareAIClient) -> None:
        self.client = client

    async def explain(
        self,
        *,
        recommendation: RecommendationResult,
        answers: dict[str, Any],
        skill_meta: dict[str, str],
        ocr_text: str,
        pages: list[tuple[int, str]] | None = None,
        lang: str = "id",
        use_llm: bool = True,
        context: str = "",
    ) -> ExplanationResult:
        base = build_rule_based_reasons(
            recommendation=recommendation,
            answers=answers,
            skill_meta=skill_meta,
            lang=lang,
        )
        if not use_llm:
            return base

        id_lang = (lang or "id").lower().startswith("id")
        system = (
            "You explain HR document recommendations. "
            "You MUST NOT change the given decision. "
            "Only use facts present in the OCR text and the provided probabilities. "
            "Return ONLY valid JSON."
        )
        payload = {
            "decision": recommendation.decision,
            "fit_score": recommendation.fit_score,
            "matched_skills": recommendation.matched_skills,
            "missing_skills": recommendation.missing_skills,
            "strengths": base.strengths,
            "gaps": base.gaps,
            "risks": base.risks,
            "context": context,
            "language": "Indonesian" if id_lang else "English",
        }
        user = (
            "Write a short explanation (3-5 sentences) for this recommendation.\n"
            "Also return up to 3 short evidence quotes copied EXACTLY from the OCR text.\n"
            "JSON schema:\n"
            '{"summary": string, "evidence_quotes": [string]}\n\n'
            f"Decision data:\n{json.dumps(payload, ensure_ascii=False)}\n\n"
            f"OCR text:\n\"\"\"\n{(ocr_text or '')[:8000]}\n\"\"\""
        )
        try:
            raw = await self.client.run_text_llm(
                system=system,
                user=user,
                max_tokens=600,
                temperature=0.2,
            )
            parsed = _parse_json(raw)
            summary = None
            quotes: list[str] = []
            if isinstance(parsed, dict):
                summary = parsed.get("summary")
                quotes = parsed.get("evidence_quotes") or parsed.get("evidence") or []
                if isinstance(quotes, str):
                    quotes = [quotes]
            if isinstance(summary, str) and summary.strip():
                base.summary = summary.strip()
            if isinstance(quotes, list):
                base.evidence = verify_quotes(
                    [str(q) for q in quotes],
                    ocr_text,
                    pages=pages,
                )
        except Exception as exc:  # noqa: BLE001
            logger.warning("LLM explanation failed, using rule-based only: %s", exc)

        return base


def _parse_json(text: str) -> Any:
    text = (text or "").strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, flags=re.IGNORECASE)
    if fence:
        text = fence.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{[\s\S]*\}", text)
        if not match:
            return None
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError:
            return None
