from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, field_validator


class TaskType(str, Enum):
    auto = "auto"
    skill_match = "skill_match"
    memo_triage = "memo_triage"
    custom = "custom"


class AnalyzeRequest(BaseModel):
    task: TaskType = TaskType.auto
    context: str = ""
    requirements: list[str] = Field(default_factory=list)
    custom_questions: dict[str, Any] = Field(default_factory=dict)
    threshold: float = Field(default=0.6, ge=0.0, le=1.0)
    explain: bool = True
    lang: str = "id"
    extract_fields: bool = True

    @field_validator("requirements")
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


class RecommendationResult(BaseModel):
    decision: str | None = None
    decision_probabilities: dict[str, float] | None = None
    fit_score: float | None = None
    matched_skills: list[str] = Field(default_factory=list)
    missing_skills: list[str] = Field(default_factory=list)
    details: dict[str, Any] = Field(default_factory=dict)


class EvidenceQuote(BaseModel):
    quote: str
    page: int | None = None


class ExplanationResult(BaseModel):
    summary: str | None = None
    strengths: list[str] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    evidence: list[EvidenceQuote] = Field(default_factory=list)


class AnalyzeResponse(BaseModel):
    ocr: OcrResult | None = None
    recommendation: RecommendationResult | None = None
    explanation: ExplanationResult | None = None
    raw_answers: dict[str, Any] = Field(default_factory=dict)


class HealthResponse(BaseModel):
    status: str
    version: str
    cloudflare_configured: bool
