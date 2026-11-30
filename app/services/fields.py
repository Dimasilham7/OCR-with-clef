from __future__ import annotations

"""Clairic-backed field extraction helpers.

Kept as `fields` for import compatibility with routes/tests.
"""

from typing import Any

from app.clients.cloudflare import CloudflareAIClient
from app.services.clairic_schemas import (
    build_readable_text,
    fields_for_document_type,
    guess_document_type_from_hint_and_answers,
    normalize_clairic_answers,
)


def guess_document_type(text: str) -> str:
    """Lightweight text heuristic (fallback when Clairic kind is missing)."""
    lower = (text or "").lower()
    if any(
        k in lower
        for k in (
            "curriculum vitae",
            "resume",
            "riwayat hidup",
            "pengalaman kerja",
            "work experience",
            "skills:",
            "keahlian",
        )
    ):
        return "cv"
    if any(k in lower for k in ("memo", "memorandum", "nota dinas")):
        return "memo"
    if any(k in lower for k in ("certificate", "sertifikat", "ijazah", "diploma")):
        return "certificate"
    if any(k in lower for k in ("payslip", "slip gaji", "salary slip")):
        return "payslip"
    if any(k in lower for k in ("leave request", "cuti", "izin tidak masuk")):
        return "leave_request"
    if any(k in lower for k in ("perjanjian", "contract", "agreement")):
        return "contract"
    soft = sum(
        1
        for k in ("skills", "experience", "education", "backend", "developer", "engineer")
        if k in lower
    )
    if soft >= 2:
        return "cv"
    return "other"


class FieldExtractionService:
    """Extract typed fields with Clairic (System One extraction)."""

    def __init__(self, client: CloudflareAIClient) -> None:
        self.client = client

    async def extract_from_media(
        self,
        *,
        state: str = "",
        images: list[dict[str, str]] | None = None,
        documents: list[dict[str, str]] | None = None,
        document_type_hint: str | None = None,
    ) -> dict[str, Any]:
        # Pass 1: broad/auto schema (or hinted schema)
        first_type = document_type_hint or "auto"
        fields = fields_for_document_type(first_type)
        result = await self.client.run_clairic(
            state=state or ("Read the attached HR document and extract the requested fields."),
            fields=fields,
            images=images,
            documents=documents,
        )
        answers = result.get("answers") or {}
        detected = guess_document_type_from_hint_and_answers(document_type_hint, answers)

        # Pass 2: if we detected a more specific type than auto, re-extract with richer schema
        if first_type in {None, "", "auto"} and detected != "other" and detected != first_type:
            typed_fields = fields_for_document_type(detected)
            # Avoid duplicate work if schemas are identical keys mostly — still re-run for richer fields
            result = await self.client.run_clairic(
                state=state
                or ("Read the attached HR document and extract the requested fields."),
                fields=typed_fields,
                images=images,
                documents=documents,
            )
            answers = result.get("answers") or {}

        normalized = normalize_clairic_answers(answers)
        values = normalized["values"]
        values["document_type"] = detected
        readable = build_readable_text(values)

        return {
            "document_type": detected,
            "values": values,
            "confidence": normalized["meta"],
            "readable_text": readable,
            "raw_answers": answers,
            "usage": result.get("usage"),
            "model": result.get("model"),
        }

    async def extract(
        self,
        text: str,
        document_type: str | None = None,
    ) -> dict[str, Any]:
        """Extract from plain text state (no file)."""
        result = await self.extract_from_media(
            state=text,
            document_type_hint=document_type,
        )
        # Shape compatible with previous fields dict consumers
        out = dict(result["values"])
        out["_confidence"] = result["confidence"]
        out["_readable_text"] = result["readable_text"]
        out["document_type"] = result["document_type"]
        return out
