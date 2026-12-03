from __future__ import annotations

import re
from typing import Any

from app.schemas import TaskType

MAX_QUESTIONS = 64
MAX_ROLES_FOR_RECOMMEND = 16

DEFAULT_ROLE_CATALOG: list[str] = [
    "Software / Backend Engineer",
    "Frontend / Mobile Developer",
    "Data Analyst",
    "Data Scientist / ML Engineer",
    "DevOps Engineer",
    "QA Engineer",
    "Product Manager",
    "UI/UX Designer",
    "Business Analyst",
    "Project Manager",
    "Marketing Specialist",
    "Finance / Accounting Specialist",
    "HR Specialist",
    "Sales Executive",
    "Customer Success Specialist",
    "Operations Specialist",
]
QUESTION_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")

DOC_TYPE_CRITERIA = {
    "cv": "Curriculum vitae / resume of a person",
    "memo": "Internal memo / memorandum / nota dinas",
    "certificate": "Certificate, diploma, or license",
    "contract": "Employment or business contract/agreement",
    "payslip": "Salary slip / payslip",
    "leave_request": "Leave / absence request",
    "other": "Other HR-related document",
}


def slugify(value: str, fallback: str = "item") -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "_", value.strip().lower()).strip("_")
    slug = slug[:80] or fallback
    if not QUESTION_ID_RE.match(slug):
        slug = fallback
    return slug


def validate_questions(questions: dict[str, Any]) -> dict[str, Any]:
    cleaned: dict[str, Any] = {}
    for key, question in questions.items():
        qid = key if QUESTION_ID_RE.match(key) else slugify(key)
        if not isinstance(question, dict) or "type" not in question or "instructions" not in question:
            continue
        qtype = question["type"]
        if qtype not in {"noul", "choice", "score"}:
            continue
        item: dict[str, Any] = {
            "type": qtype,
            "instructions": question["instructions"],
        }
        if "criteria" in question:
            item["criteria"] = question["criteria"]
        if qtype == "choice" and not isinstance(item.get("criteria"), dict):
            continue
        if qtype == "score" and not isinstance(item.get("criteria"), list):
            continue
        cleaned[qid] = item
        if len(cleaned) >= MAX_QUESTIONS:
            break
    if not cleaned:
        raise ValueError("At least one valid Clef question is required")
    return cleaned


class QuestionBuilder:
    """Build Clef questions for HR recommendation tasks."""

    def build(
        self,
        *,
        task: TaskType | str,
        context: str = "",
        requirements: list[str] | None = None,
        target_roles: list[str] | None = None,
        custom_questions: dict[str, Any] | None = None,
        document_type_hint: str | None = None,
        include_evidence: bool = True,
    ) -> tuple[dict[str, Any], dict[str, str]]:
        """
        Returns (questions, meta) where meta maps skill question ids to skill names, etc.
        """
        task_value = task.value if isinstance(task, TaskType) else str(task)
        requirements = requirements or []
        target_roles = target_roles or []
        custom_questions = custom_questions or {}
        meta: dict[str, str] = {}

        core: dict[str, Any] = {}
        evidence: dict[str, Any] = {}

        if task_value == TaskType.custom.value:
            core = dict(custom_questions)
        elif task_value == TaskType.memo_triage.value:
            core, evidence = self._memo_triage(context)
        elif task_value == TaskType.skill_match.value:
            core, evidence, meta = self._skill_match(context, requirements)
        elif task_value == TaskType.position_recommend.value:
            core, evidence, meta = self._position_recommend(context, target_roles, requirements)
        else:  # auto
            core, evidence, meta = self._auto(
                context, requirements, document_type_hint, target_roles
            )

        # Merge custom questions into core
        for key, value in custom_questions.items():
            if key not in core:
                core[key] = value

        questions = self._fit_budget(core, evidence if include_evidence else {})
        return validate_questions(questions), meta

    def build_state(
        self,
        *,
        ocr_text: str,
        context: str = "",
        requirements: list[str] | None = None,
        target_roles: list[str] | None = None,
        fields: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        state: dict[str, Any] = {
            "document_text": (ocr_text or "")[:20000],
        }
        if context:
            state["context"] = context
        if requirements:
            state["requirements"] = requirements
        if target_roles:
            state["target_roles"] = target_roles
        if fields:
            # Drop internal keys
            state["extracted_fields"] = {
                k: v for k, v in fields.items() if not str(k).startswith("_")
            }
        return state

    def _auto(
        self,
        context: str,
        requirements: list[str],
        document_type_hint: str | None,
        target_roles: list[str] | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any], dict[str, str]]:
        core: dict[str, Any] = {
            "document_type": {
                "type": "choice",
                "instructions": (
                    "What type of HR document is this? "
                    + (f"Hint from caller: {document_type_hint}." if document_type_hint else "")
                ),
                "criteria": DOC_TYPE_CRITERIA,
            }
        }
        hint = (document_type_hint or "").strip().lower()
        if target_roles:
            role_core, role_evidence, meta = self._position_recommend(
                context, target_roles, requirements
            )
            core.update(role_core)
            return core, role_evidence, meta
        if requirements or (context or "").strip():
            skill_core, skill_evidence, meta = self._skill_match(context, requirements)
            core.update(skill_core)
            return core, skill_evidence, meta
        if hint in {"cv", "auto"}:
            role_core, role_evidence, meta = self._position_recommend(context, [], requirements)
            core.update(role_core)
            return core, role_evidence, meta

        # General HR usefulness questions when no requirements given
        core["action_needed"] = {
            "type": "noul",
            "instructions": "Does this document require an HR action or decision?",
            "criteria": {
                "true": "Yes, HR should act on this document",
                "false": "No action needed; informational only",
            },
        }
        core["priority"] = {
            "type": "score",
            "instructions": "How urgent/important is this document for HR?",
            "criteria": ["Low", "Medium", "High", "Critical"],
        }
        return core, {}, {}

    def _skill_match(
        self,
        context: str,
        requirements: list[str],
    ) -> tuple[dict[str, Any], dict[str, Any], dict[str, str]]:
        core: dict[str, Any] = {}
        evidence: dict[str, Any] = {}
        meta: dict[str, str] = {}

        ctx = context or "Evaluate candidate fit for the target job (any job family) against the listed requirements."

        for req in requirements:
            sid = slugify(req, fallback="skill")
            # Avoid collisions
            base = sid
            n = 2
            while f"skill_{sid}" in core:
                sid = f"{base}_{n}"
                n += 1
            qid = f"skill_{sid}"
            meta[qid] = req
            core[qid] = {
                "type": "noul",
                "instructions": (
                    f"Based on the document and context ({ctx}), "
                    f"does the candidate demonstrate skill/requirement: '{req}'?"
                ),
                "criteria": {
                    "true": f"Clear evidence of {req}",
                    "false": f"No credible evidence of {req}",
                },
            }
            evidence[f"ev_{sid}_experience"] = {
                "type": "noul",
                "instructions": f"Is '{req}' shown in work experience sections?",
            }
            evidence[f"ev_{sid}_project"] = {
                "type": "noul",
                "instructions": f"Is '{req}' shown in projects or portfolio?",
            }
            evidence[f"ev_{sid}_cert"] = {
                "type": "noul",
                "instructions": f"Is '{req}' backed by a certificate or formal training?",
            }

        core["overall_fit"] = {
            "type": "score",
            "instructions": f"Overall fit for the role given context: {ctx}",
            "criteria": ["Poor fit", "Weak fit", "Moderate fit", "Strong fit", "Excellent fit"],
        }
        core["experience_level"] = {
            "type": "score",
            "instructions": (
                f"Does the candidate meet the experience expectations in: {ctx}? "
                "Rate experience adequacy."
            ),
            "criteria": [
                "Far below",
                "Below",
                "Meets",
                "Exceeds",
                "Far exceeds",
            ],
        }
        core["meets_min_experience"] = {
            "type": "noul",
            "instructions": (
                f"Does the candidate meet the minimum years of experience implied by: {ctx}?"
            ),
        }
        core["relevant_education"] = {
            "type": "noul",
            "instructions": "Does the candidate have relevant education for the role?",
        }
        core["decision"] = {
            "type": "choice",
            "instructions": (
                f"Hiring recommendation for this candidate given context: {ctx}"
            ),
            "criteria": {
                "strongly_recommend": "Strong match; proceed / shortlist",
                "consider": "Partial match; worth interviewing or reviewing further",
                "not_recommended": "Poor match; do not proceed",
            },
        }
        return core, evidence, meta

    def _position_recommend(
        self,
        context: str,
        target_roles: list[str],
        requirements: list[str] | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any], dict[str, str]]:
        """Score a CV against several positions (any domain) and pick the best."""
        requirements = requirements or []
        roles: list[str] = []
        seen: set[str] = set()
        for r in (target_roles or DEFAULT_ROLE_CATALOG):
            r = (r or "").strip()
            if r and r.lower() not in seen:
                seen.add(r.lower())
                roles.append(r)
        roles = roles[:MAX_ROLES_FOR_RECOMMEND]

        ctx = context or "General job-fit assessment across positions."
        req_txt = f" Key requirements: {', '.join(requirements)}." if requirements else ""

        core: dict[str, Any] = {}
        meta: dict[str, str] = {}
        best_criteria: dict[str, str] = {}
        for role in roles:
            sid = slugify(role, fallback="role")
            base = sid
            n = 2
            while f"role_{sid}" in core:
                sid = f"{base}_{n}"
                n += 1
            qid = f"role_{sid}"
            meta[qid] = role
            best_criteria[sid] = role
            core[qid] = {
                "type": "noul",
                "instructions": (
                    f"Based on the CV and context ({ctx}),{req_txt} is this candidate "
                    f"a good fit for the position '{role}'?"
                ),
                "criteria": {
                    "true": f"Skills and experience fit {role}",
                    "false": f"Weak fit for {role}",
                },
            }
        core["best_role"] = {
            "type": "choice",
            "instructions": f"Which single position is the best fit for this candidate? Context: {ctx}",
            "criteria": best_criteria,
        }
        core["overall_fit"] = {
            "type": "score",
            "instructions": f"Overall employability for the best-fitting position. Context: {ctx}",
            "criteria": ["Poor fit", "Weak fit", "Moderate fit", "Strong fit", "Excellent fit"],
        }
        return core, {}, meta

    def _memo_triage(        self, context: str
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        ctx = context or "Triage this internal memo for HR/operations."
        core: dict[str, Any] = {
            "urgent": {
                "type": "noul",
                "instructions": f"Is this memo urgent? Context: {ctx}",
            },
            "action_required": {
                "type": "noul",
                "instructions": "Does this memo require a concrete action from the recipient?",
            },
            "department": {
                "type": "choice",
                "instructions": "Which department should primarily handle this memo?",
                "criteria": {
                    "hr": "Human resources / people ops",
                    "finance": "Finance / payroll",
                    "legal": "Legal / compliance",
                    "it": "IT / systems",
                    "operations": "Operations / general management",
                    "other": "Other / unclear",
                },
            },
            "priority": {
                "type": "score",
                "instructions": "Priority level of this memo",
                "criteria": ["Low", "Medium", "High", "Critical"],
            },
            "decision": {
                "type": "choice",
                "instructions": "Recommended handling",
                "criteria": {
                    "act_now": "Act immediately",
                    "schedule": "Schedule / plan response",
                    "fyi_only": "FYI only, no action",
                },
            },
        }
        evidence: dict[str, Any] = {
            "ev_deadline_mentioned": {
                "type": "noul",
                "instructions": "Does the memo mention a deadline or due date?",
            },
            "ev_management_sender": {
                "type": "noul",
                "instructions": "Is the sender a manager / director / C-level?",
            },
        }
        return core, evidence

    def _fit_budget(
        self,
        core: dict[str, Any],
        evidence: dict[str, Any],
    ) -> dict[str, Any]:
        # Prefer keeping core questions; drop evidence first if over budget
        result = dict(core)
        remaining = MAX_QUESTIONS - len(result)
        if remaining <= 0:
            # Truncate core (keep first MAX)
            return dict(list(result.items())[:MAX_QUESTIONS])
        for key, value in evidence.items():
            if remaining <= 0:
                break
            if key in result:
                continue
            result[key] = value
            remaining -= 1
        return result
