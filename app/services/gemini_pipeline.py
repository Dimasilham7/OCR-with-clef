"""Full-Gemini pipeline via Gemini CLI: extract + decide (self-consistency) + suggest."""

from __future__ import annotations

import asyncio
import json
import logging
from collections import Counter
from typing import Any

from app.clients.gemini_cli import GeminiCliClient, GeminiCliError
from app.config import Settings, get_settings
from app.schemas import (
    AnalyzeRequest,
    AnalyzeResponse,
    DocumentTypeResult,
    ExplanationResult,
    GeneralDecision,
    GeneralRequest,
    GeneralResponse,
    GeneralSuggestion,
    OcrResult,
    RecommendationResult,
)
from app.services.clairic_schemas import (
    build_readable_text,
    fields_for_document_type,
)
from app.services.general import (
    _parse_suggestion_payload,
    _style_instructions,
    build_general_clef_questions,
    normalize_general_decision,
)
from app.services.questions import QuestionBuilder
from app.services.recommend import RecommendationService, normalize_answers

logger = logging.getLogger(__name__)


def _local_file_text(filename: str, content: bytes) -> str:
    """Best-effort local text extraction so Antigravity need not open files via tools."""
    lower = (filename or "").lower()
    try:
        if lower.endswith(".pdf") or content[:4] == b"%PDF":
            import pymupdf

            doc = pymupdf.open(stream=content, filetype="pdf")
            try:
                return "\n".join(page.get_text() for page in doc).strip()
            finally:
                doc.close()
        if lower.endswith((".txt", ".md", ".csv", ".json", ".html", ".htm")):
            return content.decode("utf-8", errors="replace").strip()
    except Exception as exc:  # noqa: BLE001
        logger.warning("Local text extract failed for %s: %s", filename, exc)
    return ""


def _schema_prompt_fields(document_type: str | None) -> dict[str, Any]:
    fields = fields_for_document_type(document_type or "auto")
    # Drop internal-only keys if any; keep instructions for the model
    out: dict[str, Any] = {}
    for key, spec in fields.items():
        if not isinstance(spec, dict):
            continue
        out[key] = {
            "type": spec.get("type"),
            "instructions": spec.get("instructions"),
        }
        if "items" in spec:
            out[key]["items"] = spec["items"]
        if "criteria" in spec:
            out[key]["criteria"] = spec["criteria"]
    return out


def aggregate_self_consistency(
    samples: list[dict[str, Any]],
    questions: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """
    Aggregate N Gemini JSON answer dicts into Clef-like raw_answers + calibration meta.
    """
    n = max(len(samples), 1)
    raw: dict[str, Any] = {}
    agreements: list[float] = []

    for qid, qspec in questions.items():
        qtype = (qspec or {}).get("type")
        values = [s.get(qid) for s in samples if isinstance(s, dict) and qid in s]

        if qtype == "noul":
            yes_votes = 0
            numeric: list[float] = []
            for v in values:
                if isinstance(v, bool):
                    yes_votes += 1 if v else 0
                elif isinstance(v, (int, float)):
                    numeric.append(float(v))
                    yes_votes += 1 if float(v) >= 0.5 else 0
                elif isinstance(v, str):
                    low = v.strip().lower()
                    if low in {"yes", "true", "y", "1", "present", "ada"}:
                        yes_votes += 1
                    elif low in {"no", "false", "n", "0", "absent", "tidak"}:
                        pass
                    else:
                        try:
                            fv = float(low)
                            numeric.append(fv)
                            yes_votes += 1 if fv >= 0.5 else 0
                        except ValueError:
                            pass
                elif isinstance(v, dict):
                    for key in ("noul", "probability", "value", "yes"):
                        if key in v and isinstance(v[key], (int, float, bool)):
                            fv = float(v[key]) if not isinstance(v[key], bool) else (1.0 if v[key] else 0.0)
                            numeric.append(fv)
                            yes_votes += 1 if fv >= 0.5 else 0
                            break
            if numeric:
                p = sum(numeric) / len(numeric)
            else:
                p = yes_votes / max(len(values), 1)
            p = max(0.0, min(1.0, float(p)))
            raw[qid] = {"type": "noul", "noul": p, "probability": p}
            # agreement: how concentrated around majority
            maj = max(p, 1.0 - p)
            agreements.append(maj)

        elif qtype == "choice":
            criteria = (qspec or {}).get("criteria") or {}
            labels = list(criteria.keys()) if isinstance(criteria, dict) else []
            votes: list[str] = []
            for v in values:
                choice = None
                if isinstance(v, str):
                    choice = v
                elif isinstance(v, dict):
                    choice = v.get("choice") or v.get("value") or v.get("selected")
                if choice is None:
                    continue
                choice_s = str(choice)
                # map label -> key if model returned label text
                if isinstance(criteria, dict) and choice_s not in criteria:
                    for k, label in criteria.items():
                        if str(label).strip().lower() == choice_s.strip().lower():
                            choice_s = str(k)
                            break
                votes.append(choice_s)
            counts = Counter(votes)
            total = sum(counts.values()) or 1
            probs = {k: counts.get(k, 0) / total for k in (labels or counts.keys())}
            # include any unexpected keys
            for k, c in counts.items():
                probs.setdefault(k, c / total)
            best = max(probs.items(), key=lambda kv: kv[1])[0] if probs else None
            raw[qid] = {
                "type": "choice",
                "choice": best,
                "probabilities": probs,
                "confidence": max(probs.values()) if probs else 0.0,
            }
            agreements.append(max(probs.values()) if probs else 0.0)

        elif qtype == "score":
            scores: list[float] = []
            for v in values:
                if isinstance(v, (int, float)):
                    scores.append(float(v))
                elif isinstance(v, str):
                    try:
                        scores.append(float(v))
                    except ValueError:
                        continue
                elif isinstance(v, dict):
                    for key in ("score", "value"):
                        if key in v and isinstance(v[key], (int, float)):
                            scores.append(float(v[key]))
                            break
            if not scores:
                raw[qid] = {"type": "score", "score": 0.0, "probabilities": {}}
                agreements.append(0.0)
                continue
            mean = sum(scores) / len(scores)
            # distribution over rounded integers 0-4
            rounded = [int(round(max(0, min(4, s)))) for s in scores]
            c = Counter(rounded)
            probs = {str(i): c.get(i, 0) / len(scores) for i in range(5)}
            criteria = (qspec or {}).get("criteria") or []
            legend = {str(i): (criteria[i] if i < len(criteria) else str(i)) for i in range(5)}
            raw[qid] = {
                "type": "score",
                "score": mean,
                "legend": legend,
                "probabilities": probs,
                "confidence": max(probs.values()) if probs else 0.0,
            }
            # agreement: 1 - normalized variance heuristic
            if len(scores) > 1:
                var = sum((s - mean) ** 2 for s in scores) / len(scores)
                agreements.append(max(0.0, 1.0 - (var / 4.0)))
            else:
                agreements.append(1.0)
        else:
            # passthrough majority raw
            if values:
                raw[qid] = values[0]

    calibration = {
        "method": "self_consistency",
        "samples": n,
        "agreement": (sum(agreements) / len(agreements)) if agreements else 0.0,
    }
    return raw, calibration


class GeminiPipeline:
    def __init__(
        self,
        client: GeminiCliClient,
        settings: Settings | None = None,
    ) -> None:
        self.client = client
        self.settings = settings or get_settings()
        self.builder = QuestionBuilder()
        self._aggregator = RecommendationService()
        # Provider-agnostic: any client with run/run_json works (agy, gemini CLI, claude CLI)
        self.provider_name = getattr(client, "provider", "gemini")
        self.default_samples = (
            self.settings.claude_samples
            if self.provider_name == "claude"
            else self.settings.gemini_samples
        )

    async def extract(
        self,
        *,
        filename: str,
        content: bytes | None = None,
        text: str = "",
        document_type_hint: str | None = "auto",
    ) -> OcrResult:
        schema = _schema_prompt_fields(document_type_hint)
        # Antigravity agent mode often cannot open local files (tool hooks). Prefer
        # local text-layer extraction, then ask the model to structure the text.
        local_text = (text or "").strip()
        warnings: list[str] = []
        attach: list[tuple[str, bytes]] | None = None
        if content is not None and not local_text:
            local_text = _local_file_text(filename or "upload.bin", content)
            if not local_text:
                if getattr(self.client, "reads_files", False):
                    # Scanned PDF / image: let the model read the file itself (OCR)
                    attach = [(filename or "upload.bin", content)]
                    warnings.append("No local text layer; document read by the model (OCR)")
                else:
                    warnings.append(
                        "No local text layer found; Antigravity may not be able to open binary files"
                    )

        prompt = (
            "You are a document extraction engine. Read the DOCUMENT TEXT below "
            "and return ONLY a JSON object whose keys match this schema. "
            "Use null for missing values. For list fields return arrays of strings.\n\n"
            f"Schema:\n{json.dumps(schema, ensure_ascii=False)}\n\n"
            "Also include key \"document_type\" with one of: "
            "cv, memo, certificate, contract, payslip, leave_request, other.\n"
        )
        if attach:
            prompt += (
                "\nDOCUMENT: the document has no text layer. Open the attached file with the "
                "Read tool, transcribe it, and also put the full transcribed text in key "
                "\"body_text\". Do not use any other tool.\n"
            )
        else:
            prompt += "Do not call tools. Answer from the provided text only.\n"
        if local_text:
            prompt += f"\nDOCUMENT TEXT:\n\"\"\"\n{local_text[:20000]}\n\"\"\"\n"
        elif not attach:
            prompt += "\nDOCUMENT TEXT: (empty)\n"

        try:
            # Text only unless the client can read files (scans) — avoids agy tool hooks
            data = await self.client.run_json(prompt, files=attach)
        except GeminiCliError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise GeminiCliError(str(exc), status_code=502) from exc
        values = {k: v for k, v in data.items() if not str(k).startswith("_")}
        doc_type = str(
            values.get("document_type")
            or document_type_hint
            or "other"
        ).strip().lower() or "other"
        values["document_type"] = doc_type
        readable = build_readable_text(values)
        if not readable.strip() and text.strip():
            readable = text.strip()

        if not readable.strip() and local_text:
            readable = local_text
        return OcrResult(
            method=f"{self.provider_name}_cli",
            pages=[],
            full_text=readable,
            fields=values,
            document_type=DocumentTypeResult(value=doc_type),
            warnings=warnings,
        )

    async def decide(
        self,
        *,
        questions: dict[str, Any],
        state: str | dict[str, Any],
        samples: int | None = None,
        files: list[tuple[str, bytes]] | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        n = int(samples if samples is not None else self.default_samples)
        n = max(1, min(7, n))

        if isinstance(state, dict):
            state_text = json.dumps(state, ensure_ascii=False)[:16000]
        else:
            state_text = (state or "")[:16000]

        q_prompt = (
            "You are a calibrated decision model. Given the document STATE and QUESTIONS, "
            "answer EVERY question id. Return ONLY JSON object mapping question id -> answer.\n"
            "Do not call tools. Do not explain. JSON only.\n"
            "Answer formats:\n"
            "- noul: number 0..1 (probability the statement is true / present)\n"
            "- choice: {\"choice\": \"<criteria_key>\", \"probabilities\": {key: float}}\n"
            "- score: {\"score\": <0-4 float>}\n\n"
            f"QUESTIONS:\n{json.dumps(questions, ensure_ascii=False)}\n\n"
            f"STATE:\n\"\"\"\n{state_text}\n\"\"\"\n"
        )

        async def one_sample() -> dict[str, Any]:
            return await self.client.run_json(q_prompt, files=files)

        results = await asyncio.gather(
            *[one_sample() for _ in range(n)],
            return_exceptions=True,
        )
        ok: list[dict[str, Any]] = []
        errors: list[str] = []
        for r in results:
            if isinstance(r, Exception):
                errors.append(str(r))
            elif isinstance(r, dict):
                ok.append(r)
        if not ok:
            raise GeminiCliError(
                f"All {n} Gemini decide samples failed: {errors[:3]}",
                status_code=502,
            )
        raw, calibration = aggregate_self_consistency(ok, questions)
        if errors:
            calibration["sample_errors"] = len(errors)
        return raw, calibration

    async def suggest_long(
        self,
        *,
        purpose: str,
        instruction: str,
        text: str,
        output_style: str,
        lang: str,
        decision: Any = None,
        raw_answers: dict[str, Any] | None = None,
    ) -> GeneralSuggestion:
        id_lang = (lang or "id").lower().startswith("id")
        lang_name = "Indonesian" if id_lang else "English"
        style_line = _style_instructions(output_style, lang)
        system_bits = (
            f"Write the user-facing narrative in {lang_name}. "
            "Return ONLY a JSON object with keys: title, summary, long_text, "
            "action_items (array of strings), sections (array of {heading, content}). "
            "long_text must be substantial markdown when detail is needed."
        )
        prompt = (
            f"{system_bits}\n\n"
            f"Purpose:\n{purpose}\n\n"
            f"Extra instruction:\n{instruction or '(none)'}\n\n"
            f"Output style:\n{style_line}\n\n"
            f"Structured decision:\n{json.dumps(decision, ensure_ascii=False, default=str)[:4000]}\n\n"
            f"Raw answers:\n{json.dumps(raw_answers or {}, ensure_ascii=False)[:4000]}\n\n"
            f"Source content:\n\"\"\"\n{text[:12000]}\n\"\"\"\n"
        )
        try:
            raw_text = await self.client.run(prompt)
            return _parse_suggestion_payload(raw_text)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Gemini long suggestion failed: %s", exc)
            return GeneralSuggestion(
                title=purpose,
                summary="Suggestion unavailable",
                long_text=f"# {purpose}\n\n(LLM suggestion failed: {exc})\n\n## Source excerpt\n{text[:1500]}",
                action_items=[],
                sections=[],
            )

    async def analyze(
        self,
        *,
        request: AnalyzeRequest,
        filename: str,
        content: bytes,
    ) -> AnalyzeResponse:
        ocr = await self.extract(
            filename=filename,
            content=content,
            document_type_hint=None,
        )
        questions, meta = self.builder.build(
            task=request.task,
            context=request.context,
            requirements=request.requirements,
            target_roles=request.target_roles,
            custom_questions=request.custom_questions,
            document_type_hint=(
                ocr.document_type.value if ocr.document_type else None
            ),
            include_evidence=True,
        )
        state = self.builder.build_state(
            ocr_text=ocr.full_text,
            context=request.context,
            requirements=request.requirements,
            target_roles=request.target_roles,
            fields=ocr.fields,
        )
        raw_answers, calibration = await self.decide(questions=questions, state=state)
        normalized = normalize_answers(raw_answers)
        recommendation = self._aggregator.aggregate(
            request=request,
            answers=normalized,
            skill_meta=meta,
        )
        recommendation.details = {
            **(recommendation.details or {}),
            "calibration": calibration,
            "provider": self.provider_name,
        }

        explanation = None
        if request.explain:
            sug = await self.suggest_long(
                purpose=request.context or f"HR task {request.task.value}",
                instruction="Explain the hiring recommendation briefly then in detail.",
                text=ocr.full_text,
                output_style="analysis",
                lang=request.lang,
                decision=recommendation.model_dump(),
                raw_answers=raw_answers,
            )
            explanation = ExplanationResult(
                summary=sug.summary or sug.title,
                strengths=sug.action_items[:5],
                gaps=[],
                risks=[],
                evidence=[],
            )
            if sug.long_text:
                explanation.summary = (explanation.summary or "") + "\n\n" + sug.long_text[:2000]

        return AnalyzeResponse(
            ocr=ocr,
            recommendation=recommendation,
            explanation=explanation,
            raw_answers={**raw_answers, "_calibration": calibration},
        )

    async def general(
        self,
        *,
        request: GeneralRequest,
        filename: str | None = None,
        content: bytes | None = None,
    ) -> GeneralResponse:
        warnings: list[str] = []
        ocr: OcrResult | None = None
        source_text = request.text or ""

        if content is not None and filename:
            ocr = await self.extract(
                filename=filename,
                content=content,
                text=request.text,
                document_type_hint=request.document_type_hint,
            )
            source_text = ocr.full_text or source_text
        elif request.extract_fields and source_text.strip():
            ocr = await self.extract(
                filename="text.txt",
                text=source_text,
                document_type_hint=request.document_type_hint,
            )
            source_text = ocr.full_text or source_text

        if not source_text.strip():
            raise ValueError("Provide non-empty text and/or a file")

        raw_answers: dict[str, Any] = {}
        decision: GeneralDecision | None = None
        if request.use_clef:
            try:
                questions = build_general_clef_questions(request)
                raw_answers, calibration = await self.decide(
                    questions=questions,
                    state=source_text,
                )
                decision = normalize_general_decision(
                    raw_answers,
                    options=request.options,
                    checklist=request.checklist,
                )
                decision.details = {
                    **(decision.details or {}),
                    "calibration": calibration,
                    "provider": self.provider_name,
                }
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"Gemini decide failed: {exc}")

        suggestion = await self.suggest_long(
            purpose=request.purpose,
            instruction=request.instruction,
            text=source_text,
            output_style=request.output_style,
            lang=request.lang,
            decision=decision.model_dump() if decision else None,
            raw_answers=raw_answers,
        )

        return GeneralResponse(
            purpose=request.purpose,
            ocr=ocr,
            decision=decision,
            suggestion=suggestion,
            raw_answers=raw_answers,
            warnings=warnings,
        )
