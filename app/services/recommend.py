from __future__ import annotations

from typing import Any

from app.schemas import AnalyzeRequest, RecommendationResult, RoleFit
from app.services.questions import QuestionBuilder


def _noul_prob(answer: Any) -> float | None:
    if answer is None:
        return None
    if isinstance(answer, (int, float)):
        return float(answer)
    if isinstance(answer, dict):
        for key in ("probability", "p", "value", "yes"):
            if key in answer and isinstance(answer[key], (int, float)):
                return float(answer[key])
        # nested
        if "answer" in answer:
            return _noul_prob(answer["answer"])
    return None


def _choice_answer(answer: Any) -> tuple[str | None, dict[str, float]]:
    if not isinstance(answer, dict):
        if isinstance(answer, str):
            return answer, {}
        return None, {}
    probs: dict[str, float] = {}
    raw_probs = answer.get("probabilities") or answer.get("probs") or answer.get("options")
    if isinstance(raw_probs, dict):
        for k, v in raw_probs.items():
            if isinstance(v, (int, float)):
                probs[str(k)] = float(v)
            elif isinstance(v, dict) and isinstance(v.get("probability"), (int, float)):
                probs[str(k)] = float(v["probability"])
    chosen = answer.get("value") or answer.get("choice") or answer.get("selected")
    if chosen is None and probs:
        chosen = max(probs.items(), key=lambda kv: kv[1])[0]
    return (str(chosen) if chosen is not None else None), probs


def _score_value(answer: Any) -> float | None:
    if isinstance(answer, (int, float)):
        return float(answer)
    if isinstance(answer, dict):
        for key in ("score", "value", "probability"):
            if key in answer and isinstance(answer[key], (int, float)):
                return float(answer[key])
    return None


def normalize_answers(raw_answers: dict[str, Any]) -> dict[str, Any]:
    """Normalize Clef answer shapes into a consistent dict."""
    out: dict[str, Any] = {}
    for key, value in (raw_answers or {}).items():
        # Prefer score when an explicit score is present (even if probs exist)
        if isinstance(value, dict) and "score" in value:
            out[key] = {
                "type": "score",
                "value": _score_value(value),
                "raw": value,
            }
            continue

        if isinstance(value, dict) and any(
            k in value for k in ("probabilities", "probs", "options", "choice", "selected")
        ):
            choice, probs = _choice_answer(value)
            out[key] = {
                "type": "choice",
                "value": choice,
                "probabilities": probs,
                "raw": value,
            }
            continue

        p = _noul_prob(value)
        if p is not None and not (
            isinstance(value, dict) and value.get("type") == "choice"
        ):
            # Heuristic: plain float / noul-like
            if isinstance(value, (int, float)) or (
                isinstance(value, dict)
                and not any(k in value for k in ("criteria",))
            ):
                out[key] = {"type": "noul", "probability": p, "raw": value}
                continue
        out[key] = {"type": "unknown", "raw": value}
    return out


class RecommendationService:
    """Aggregate normalized decide answers into a RecommendationResult (provider-agnostic)."""

    def __init__(self) -> None:
        self.builder = QuestionBuilder()

    def aggregate(
        self,
        *,
        request: AnalyzeRequest,
        answers: dict[str, Any],
        skill_meta: dict[str, str],
    ) -> RecommendationResult:
        threshold = request.threshold
        matched: list[str] = []
        missing: list[str] = []
        details: dict[str, Any] = {}

        role_scores: dict[str, float] = {}
        role_names = {q: n for q, n in skill_meta.items() if q.startswith("role_")}

        for qid, skill in skill_meta.items():
            if qid in role_names:
                prob = (answers.get(qid) or {}).get("probability")
                if prob is not None:
                    role_scores[skill] = float(prob)
                    details[qid] = {"role": skill, "probability": float(prob)}
                continue
            ans = answers.get(qid) or {}
            prob = ans.get("probability")
            if prob is None and isinstance(ans.get("raw"), (int, float)):
                prob = float(ans["raw"])
            details[qid] = {"skill": skill, "probability": prob}
            if prob is None:
                continue
            if prob >= threshold:
                matched.append(skill)
            else:
                missing.append(skill)

        decision = None
        decision_probs: dict[str, float] | None = None
        if "decision" in answers:
            decision = answers["decision"].get("value")
            decision_probs = answers["decision"].get("probabilities") or None

        fit_score = None
        if "overall_fit" in answers:
            raw_score = answers["overall_fit"].get("value")
            if isinstance(raw_score, (int, float)):
                # Clef score is typically 0..n-1 weighted; normalize if looks like index
                # Prefer probabilities if present on raw
                raw = answers["overall_fit"].get("raw") or {}
                probs = raw.get("probabilities") if isinstance(raw, dict) else None
                if isinstance(probs, dict) and probs:
                    # weighted average of level indices
                    total = 0.0
                    weight = 0.0
                    for idx, (level, p) in enumerate(probs.items()):
                        try:
                            pf = float(p)
                        except (TypeError, ValueError):
                            continue
                        total += idx * pf
                        weight += pf
                    if weight > 0:
                        max_idx = max(len(probs) - 1, 1)
                        fit_score = total / weight / max_idx
                else:
                    # assume already 0..1 or 0..4
                    fit_score = float(raw_score)
                    if fit_score > 1.0:
                        fit_score = fit_score / 4.0
                fit_score = max(0.0, min(1.0, float(fit_score)))

        # Memo triage extras
        for key in (
            "urgent",
            "action_required",
            "priority",
            "department",
            "meets_min_experience",
            "relevant_education",
            "experience_level",
            "document_type",
            "action_needed",
        ):
            if key in answers:
                details[key] = answers[key]

        # Auto-derive decision for skill_match if missing
        if decision is None and skill_meta:
            if not missing and matched:
                decision = "strongly_recommend"
            elif matched and missing:
                decision = "consider"
            elif not matched and missing:
                decision = "not_recommended"

        recommended_roles: list[RoleFit] = []
        best_role: str | None = None
        if role_names:
            ranked = sorted(role_scores.items(), key=lambda kv: kv[1], reverse=True)
            recommended_roles = [
                RoleFit(role=r, fit_probability=p, rank=i + 1)
                for i, (r, p) in enumerate(ranked)
            ]
            chosen = (answers.get("best_role") or {}).get("value")
            if chosen:
                chosen = str(chosen)
                if f"role_{chosen}" in role_names:
                    best_role = role_names[f"role_{chosen}"]
                elif chosen in role_names:
                    best_role = role_names[chosen]
                elif chosen in role_names.values():
                    best_role = chosen
            if best_role is None and ranked:
                best_role = ranked[0][0]

        return RecommendationResult(
            best_role=best_role,
            role_scores=role_scores,
            recommended_roles=recommended_roles,
            decision=decision,
            decision_probabilities=decision_probs,
            fit_score=fit_score,
            matched_skills=matched,
            missing_skills=missing,
            details=details,
        )
