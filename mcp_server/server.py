"""MCP server exposing OCR / analyze / general tools for Claude Code."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

from app.api.deps import (
    get_explain_service,
    get_gemini_pipeline,
    get_general_service,
    get_ocr_service,
    get_recommend_service,
    resolve_provider,
)
from app.schemas import (
    AnalyzeRequest,
    DocumentTypeResult,
    GeneralRequest,
    OcrResult,
    Provider,
    TaskType,
)

mcp = FastMCP("ocr-clef")


def _read_file(path: str) -> tuple[str, bytes]:
    p = Path(path).expanduser().resolve()
    if not p.exists() or not p.is_file():
        raise FileNotFoundError(f"File not found: {p}")
    return p.name, p.read_bytes()


@mcp.tool()
async def ocr_document(
    path: str,
    provider: str = "cloudflare",
    document_type_hint: str = "auto",
) -> dict[str, Any]:
    """Extract structured fields + readable text from a document file (PDF/image)."""
    filename, content = _read_file(path)
    prov = resolve_provider(provider)
    if prov == Provider.gemini:
        ocr = await get_gemini_pipeline().extract(
            filename=filename,
            content=content,
            document_type_hint=document_type_hint,
        )
    else:
        ocr, _ = await get_ocr_service().extract(
            filename=filename,
            content=content,
            content_type=None,
            document_type_hint=document_type_hint,
            extract_fields=True,
        )
    return ocr.model_dump()


@mcp.tool()
async def analyze_cv(
    path: str,
    requirements: list[str] | None = None,
    context: str = "Junior Machine Learning / Data Analyst",
    provider: str = "cloudflare",
    threshold: float = 0.6,
    explain: bool = True,
    lang: str = "id",
) -> dict[str, Any]:
    """Analyze a CV/PDF for skill match and hiring recommendation."""
    filename, content = _read_file(path)
    req = AnalyzeRequest(
        task=TaskType.skill_match,
        context=context,
        requirements=requirements or ["Python", "Machine Learning"],
        threshold=threshold,
        explain=explain,
        lang=lang,
        provider=resolve_provider(provider),
    )
    prov = resolve_provider(provider)
    if prov == Provider.gemini:
        result = await get_gemini_pipeline().analyze(
            request=req, filename=filename, content=content
        )
        return result.model_dump()

    ocr, images = await get_ocr_service().extract(
        filename=filename,
        content=content,
        content_type=None,
        document_type_hint=None,
        extract_fields=True,
    )
    recommendation, raw_answers, skill_meta, normalized = await get_recommend_service().recommend(
        request=req,
        ocr_text=ocr.full_text,
        fields=ocr.fields,
        images=images,
        document_type_hint=ocr.document_type.value if ocr.document_type else None,
    )
    pages = [(p.page, p.markdown) for p in ocr.pages]
    explanation = await get_explain_service().explain(
        recommendation=recommendation,
        answers=normalized,
        skill_meta=skill_meta,
        ocr_text=ocr.full_text,
        pages=pages,
        lang=req.lang,
        use_llm=req.explain,
        context=req.context,
    )
    return {
        "ocr": ocr.model_dump(),
        "recommendation": recommendation.model_dump(),
        "explanation": explanation.model_dump() if explanation else None,
        "raw_answers": raw_answers,
    }


@mcp.tool()
async def general_suggest(
    purpose: str,
    text: str = "",
    path: str | None = None,
    options: list[str] | None = None,
    checklist: list[str] | None = None,
    output_style: str = "suggestion",
    provider: str = "cloudflare",
    lang: str = "id",
    instruction: str = "",
) -> dict[str, Any]:
    """General-purpose suggestion: any purpose, optional file, long-form output."""
    if not (text or "").strip() and not path:
        raise ValueError("Provide text and/or path")

    body = GeneralRequest(
        purpose=purpose,
        text=text or "",
        instruction=instruction,
        options=options or [],
        checklist=checklist or [],
        output_style=output_style,
        lang=lang,
        provider=resolve_provider(provider),
    )
    prov = resolve_provider(provider)
    filename = None
    content = None
    if path:
        filename, content = _read_file(path)

    if prov == Provider.gemini:
        result = await get_gemini_pipeline().general(
            request=body, filename=filename, content=content
        )
        return result.model_dump()

    ocr_result: OcrResult | None = None
    images: list[tuple[bytes, str]] = []
    source_text = body.text or ""
    if content is not None and filename:
        ocr_result, images = await get_ocr_service().extract(
            filename=filename,
            content=content,
            content_type=None,
            document_type_hint=body.document_type_hint,
            extract_fields=body.extract_fields,
        )
        source_text = ocr_result.full_text or source_text
    elif body.extract_fields and source_text.strip():
        from app.api.deps import get_field_service

        extracted = await get_field_service().extract(
            source_text,
            document_type=body.document_type_hint or "auto",
        )
        readable = extracted.get("_readable_text")
        if isinstance(readable, str) and readable.strip():
            source_text = readable
        ocr_result = OcrResult(
            method="clairic",
            pages=[],
            full_text=source_text,
            fields=extracted,
            document_type=DocumentTypeResult(
                value=str(
                    extracted.get("document_type")
                    or body.document_type_hint
                    or "other"
                )
            ),
        )

    result = await get_general_service().run(
        request=body,
        source_text=source_text,
        ocr_result=ocr_result,
        images=images,
    )
    return result.model_dump()


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
