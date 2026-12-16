from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, field_validator


class TaskType(str, Enum):
    auto = "auto"
    skill_match = "skill_match"
    position_recommend = "position_recommend"
    memo_triage = "memo_triage"
    custom = "custom"


class Provider(str, Enum):
    gemini = "gemini"
    claude = "claude"


class AnalyzeRequest(BaseModel):
    task: TaskType = TaskType.auto
    context: str = Field(
        default="",
        description="Target job/role/team context (any domain). Optional.",
    )
    requirements: list[str] = Field(
        default_factory=list,
        description="Skills/requirements to check, any domain (engineering, sales, finance, HR, ...).",
    )
    target_roles: list[str] = Field(
        default_factory=list,
        description="Positions to score the candidate against; empty with task=position_recommend uses a default catalog.",
    )
    custom_questions: dict[str, Any] = Field(default_factory=dict)
    threshold: float = Field(default=0.6, ge=0.0, le=1.0)
    explain: bool = True
    lang: str = "id"
    extract_fields: bool = Field(
        default=True,
        description=(
            "Ask the model for structured fields (name, skills, ...). False skips the LLM read "
            "entirely when the file has a text layer — cheapest for screening."
        ),
    )
    provider: Provider | None = Field(
        default=None,
        description="gemini (Antigravity CLI) or claude (Claude Code CLI). Default from DEFAULT_PROVIDER.",
    )

    @field_validator("requirements", "target_roles")
    @classmethod
    def strip_requirements(cls, value: list[str]) -> list[str]:
        return [item.strip() for item in value if item and item.strip()]


class RecommendRequest(AnalyzeRequest):
    text: str = Field(..., min_length=1)
    document_type_hint: str | None = None


class OcrPage(BaseModel):
    page: int
    markdown: str
    char_count: int = 0
    unreadable_count: int = 0
    low_quality: bool = False


class DocumentTypeResult(BaseModel):
    value: str
    probability: float | None = None
    probabilities: dict[str, float] | None = None


class OcrResult(BaseModel):
    method: str
    pages: list[OcrPage] = Field(default_factory=list)
    full_text: str = ""
    fields: dict[str, Any] | None = None
    document_type: DocumentTypeResult | None = None
    warnings: list[str] = Field(default_factory=list)


class RoleFit(BaseModel):
    role: str
    fit_probability: float
    rank: int


class RecommendationResult(BaseModel):
    best_role: str | None = None
    role_scores: dict[str, float] = Field(default_factory=dict)
    recommended_roles: list[RoleFit] = Field(default_factory=list)
    decision: str | None = None
    decision_probabilities: dict[str, float] | None = None
    fit_score: float | None = None
    matched_skills: list[str] = Field(default_factory=list)
    missing_skills: list[str] = Field(default_factory=list)
    details: dict[str, Any] = Field(default_factory=dict)


class EvidenceQuote(BaseModel):
    quote: str
    page: int | None = None
    criterion: str | None = None


class ExplanationResult(BaseModel):
    summary: str | None = None
    strengths: list[str] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    evidence: list[EvidenceQuote] = Field(default_factory=list)
    next_steps: list[str] = Field(default_factory=list)


class AnalyzeResponse(BaseModel):
    ocr: OcrResult | None = None
    recommendation: RecommendationResult | None = None
    explanation: ExplanationResult | None = None
    raw_answers: dict[str, Any] = Field(default_factory=dict)


class HealthResponse(BaseModel):
    status: str
    version: str
    gemini_cli_available: bool = False
    claude_cli_available: bool = False
    default_provider: str = "gemini"
    cv_quota: dict[str, Any] | None = None
    claude_routing: dict[str, dict[str, str]] | None = None
    gemini_routing: dict[str, dict[str, str]] | None = None


class GeneralRequest(BaseModel):
    """Flexible request: any purpose, optional structured decide, long-form suggestion."""

    purpose: str = Field(
        ...,
        min_length=3,
        description="What to analyze / decide / suggest (any domain)",
    )
    text: str = ""
    instruction: str = Field(
        default="",
        description="Extra guidance for the long-form suggestion",
    )
    options: list[str] = Field(
        default_factory=list,
        description="Optional choices to rank/pick",
    )
    checklist: list[str] = Field(
        default_factory=list,
        description="Optional checklist items to score presence",
    )
    custom_questions: dict[str, Any] = Field(default_factory=dict)
    output_style: str = Field(
        default="suggestion",
        description="suggestion | plan | analysis | free",
    )
    lang: str = "id"
    extract_fields: bool = True
    document_type_hint: str | None = "auto"
    use_clef: bool = True
    max_tokens: int = Field(default=2048, ge=256, le=8192)
    temperature: float = Field(default=0.4, ge=0.0, le=1.0)
    provider: Provider | None = Field(
        default=None,
        description="gemini (Antigravity CLI) or claude (Claude Code CLI). Default from DEFAULT_PROVIDER.",
    )

    @field_validator("options", "checklist")
    @classmethod
    def strip_list(cls, value: list[str]) -> list[str]:
        return [item.strip() for item in value if item and item.strip()]

    @field_validator("purpose", "instruction", "text")
    @classmethod
    def strip_str(cls, value: str) -> str:
        return (value or "").strip()

    @field_validator("output_style")
    @classmethod
    def normalize_style(cls, value: str) -> str:
        style = (value or "suggestion").strip().lower()
        allowed = {"suggestion", "plan", "analysis", "free"}
        return style if style in allowed else "suggestion"


class GeneralDecision(BaseModel):
    best_option: str | None = None
    option_probabilities: dict[str, float] | None = None
    checklist_scores: dict[str, float] = Field(default_factory=dict)
    details: dict[str, Any] = Field(default_factory=dict)


class GeneralSuggestion(BaseModel):
    title: str | None = None
    summary: str | None = None
    long_text: str = ""
    action_items: list[str] = Field(default_factory=list)
    sections: list[dict[str, str]] = Field(default_factory=list)


class GeneralResponse(BaseModel):
    purpose: str
    ocr: OcrResult | None = None
    decision: GeneralDecision | None = None
    suggestion: GeneralSuggestion | None = None
    raw_answers: dict[str, Any] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
