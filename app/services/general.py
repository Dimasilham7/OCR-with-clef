"""General-purpose analyze + suggest pipeline (any domain, long-form output)."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from app.schemas import (
    GeneralDecision,
    GeneralRequest,
    GeneralResponse,
    GeneralSuggestion,
    OcrResult,
)
from app.services.questions import slugify, validate_questions

logger = logging.getLogger(__name__)


def build_general_clef_questions(request: GeneralRequest) -> dict[str, Any]:
    """Build optional Clef questions from options / checklist / custom."""
    questions: dict[str, Any] = {}

    if request.options:
        criteria = {slugify(opt, f"opt_{i}"): opt for i, opt in enumerate(request.options)}
        # Keep stable mapping: criteria keys -> labels
        questions["best_option"] = {
            "type": "choice",
            "instructions": (
                "Pick the single best option for the stated purpose, "
                f"based only on the document/text. Purpose: {request.purpose}"
            ),
            "criteria": criteria,
        }
        for key, label in criteria.items():
            questions[f"score_{key}"] = {
                "type": "score",
                "instructions": (
                    f"How well does option '{label}' fit the purpose "
                    f"'{request.purpose}' given the content?"
                ),
                "criteria": [
                    "Poor fit",
                    "Weak fit",
                    "Moderate fit",
                    "Strong fit",
                    "Excellent fit",
                ],
            }

    for item in request.checklist:
        qid = f"check_{slugify(item)}"
        questions[qid] = {
            "type": "noul",
            "instructions": (
                f"Is this item clearly supported / present / true in the content: {item}?"
            ),
        }

    for key, value in (request.custom_questions or {}).items():
        if key not in questions:
            questions[key] = value

    if not questions:
        # Lightweight quality signal even when no options/checklist
        questions["content_sufficient"] = {
            "type": "noul",
            "instructions": (
                "Is the provided content sufficient to make a useful recommendation "
                f"for this purpose: {request.purpose}?"
            ),
        }
        questions["overall_fit"] = {
            "type": "score",
            "instructions": (
                f"Overall how actionable/useful is this content for: {request.purpose}"
            ),
            "criteria": [
                "Not useful",
                "Slightly useful",
                "Moderately useful",
                "Very useful",
                "Excellent",
            ],
        }

    return validate_questions(questions)


def normalize_general_decision(
    raw_answers: dict[str, Any],
    *,
    options: list[str],
    checklist: list[str],
) -> GeneralDecision:
    details: dict[str, Any] = {}
    best_option: str | None = None
    option_probabilities: dict[str, float] | None = None
    checklist_scores: dict[str, float] = {}

    best = raw_answers.get("best_option") or {}
    if isinstance(best, dict):
        choice = best.get("choice") or best.get("value")
        probs = best.get("probabilities")
        # Map slug keys back to labels when possible
        slug_to_label = {slugify(opt, f"opt_{i}"): opt for i, opt in enumerate(options)}
        if isinstance(choice, str):
            best_option = slug_to_label.get(choice, choice)
        if isinstance(probs, dict):
            option_probabilities = {
                slug_to_label.get(str(k), str(k)): float(v)
                for k, v in probs.items()
                if isinstance(v, (int, float))
            }
        details["best_option_raw"] = best

    for item in checklist:
        qid = f"check_{slugify(item)}"
        ans = raw_answers.get(qid) or {}
        prob = ans.get("noul")
        if prob is None:
            prob = ans.get("probability")
        if isinstance(prob, (int, float)):
            checklist_scores[item] = float(prob)
            details[qid] = ans

    for key, value in raw_answers.items():
        if key.startswith("score_") or key in {"content_sufficient", "overall_fit"}:
            details[key] = value

    return GeneralDecision(
        best_option=best_option,
        option_probabilities=option_probabilities,
        checklist_scores=checklist_scores,
        details=details,
    )


def _style_instructions(style: str, lang: str) -> str:
    id_lang = (lang or "id").lower().startswith("id")
    if style == "plan":
        return (
            "Tulis rencana langkah demi langkah yang detail dan actionable."
            if id_lang
            else "Write a detailed, actionable step-by-step plan."
        )
    if style == "analysis":
        return (
            "Tulis analisis mendalam: temuan, interpretasi, implikasi, dan rekomendasi."
            if id_lang
            else "Write a deep analysis: findings, interpretation, implications, recommendations."
        )
    if style == "free":
        return (
            "Tulis respons panjang yang paling berguna sesuai purpose user."
            if id_lang
            else "Write the most useful long-form response for the user's purpose."
        )
    return (
        "Tulis saran/rekomendasi panjang yang konkret dan bisa langsung dipakai."
        if id_lang
        else "Write a concrete, long-form recommendation that can be used immediately."
    )


def _parse_suggestion_payload(text: str) -> GeneralSuggestion:
    cleaned = (text or "").strip()
    if not cleaned:
        return GeneralSuggestion(long_text="")

    # Try fenced JSON then raw JSON object
    candidates: list[str] = []
    fence = re.search(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", cleaned)
    if fence:
        candidates.append(fence.group(1))
    brace = re.search(r"\{[\s\S]*\}", cleaned)
    if brace:
        candidates.append(brace.group(0))

    for raw in candidates:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if not isinstance(data, dict):
            continue
        long_text = str(
            data.get("long_text")
            or data.get("content")
            or data.get("body")
            or data.get("markdown")
            or ""
        ).strip()
        action_items = data.get("action_items") or data.get("actions") or []
        if not isinstance(action_items, list):
            action_items = []
        sections = data.get("sections") or []
        parsed_sections: list[dict[str, str]] = []
        if isinstance(sections, list):
            for sec in sections:
                if isinstance(sec, dict) and (sec.get("heading") or sec.get("title")):
                    parsed_sections.append(
                        {
                            "heading": str(sec.get("heading") or sec.get("title") or ""),
                            "content": str(sec.get("content") or sec.get("body") or ""),
                        }
                    )
        if long_text or action_items or parsed_sections:
            return GeneralSuggestion(
                title=(str(data["title"]).strip() if data.get("title") else None),
                summary=(str(data["summary"]).strip() if data.get("summary") else None),
                long_text=long_text or cleaned,
                action_items=[str(x).strip() for x in action_items if str(x).strip()],
                sections=parsed_sections,
            )

    # Fallback: entire model output is the long suggestion
    title = None
    first_line = cleaned.splitlines()[0].strip() if cleaned else ""
    if first_line.startswith("#"):
        title = first_line.lstrip("#").strip() or None
    return GeneralSuggestion(title=title, summary=None, long_text=cleaned)


