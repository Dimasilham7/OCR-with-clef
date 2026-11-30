from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app import __version__
from app.api.deps import (
    get_explain_service,
    get_field_service,
    get_general_service,
    get_ocr_service,
    get_recommend_service,
)
from app.clients.cloudflare import CloudflareAIError
from app.config import get_settings
from app.schemas import (
    AnalyzeRequest,
    AnalyzeResponse,
    DocumentTypeResult,
    GeneralRequest,
    GeneralResponse,
    HealthResponse,
    OcrResult,
    RecommendRequest,
)

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    settings = get_settings()
    return HealthResponse(
        status="ok",
        version=__version__,
        cloudflare_configured=bool(
            settings.cloudflare_account_id and settings.cloudflare_api_token
        ),
    )


@router.post("/api/v1/ocr", response_model=AnalyzeResponse)
async def ocr_only(
    file: UploadFile = File(...),
    extract_fields: bool = Form(default=True),
    document_type_hint: str | None = Form(default=None),
) -> AnalyzeResponse:
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Empty file upload")

    try:
        ocr_service = get_ocr_service()
        ocr_result, _images = await ocr_service.extract(
            filename=file.filename or "upload.bin",
            content=content,
            content_type=file.content_type,
            document_type_hint=document_type_hint,
            extract_fields=extract_fields,
        )
        return AnalyzeResponse(ocr=ocr_result)
    except CloudflareAIError as exc:
        raise _cloudflare_http_error(exc) from exc


@router.post("/api/v1/recommend", response_model=AnalyzeResponse)
async def recommend_only(body: RecommendRequest) -> AnalyzeResponse:
    try:
        fields = None
        ocr_text = body.text
        if body.extract_fields:
            extracted = await get_field_service().extract(
                body.text,
                document_type=body.document_type_hint,
            )
            fields = extracted
            # Prefer Clairic readable composition when available
            readable = extracted.get("_readable_text")
            if isinstance(readable, str) and readable.strip():
                ocr_text = readable

        return await _run_recommendation(
            request=body,
            ocr_text=ocr_text,
            fields=fields,
            images=[],
            document_type_hint=body.document_type_hint
            or (fields or {}).get("document_type"),
            ocr_result=OcrResult(
                method="clairic" if fields else "provided_text",
                pages=[],
                full_text=ocr_text,
                fields=fields,
                document_type=DocumentTypeResult(
                    value=str(
                        (fields or {}).get("document_type")
                        or body.document_type_hint
                        or "other"
                    )
                )
                if fields or body.document_type_hint
                else None,
            ),
        )
    except CloudflareAIError as exc:
        raise _cloudflare_http_error(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/v1/analyze", response_model=AnalyzeResponse)
async def analyze(
    file: UploadFile = File(...),
    request: str = Form(
        ...,
        description="JSON string of AnalyzeRequest",
    ),
) -> AnalyzeResponse:
    try:
        payload = json.loads(request)
        analyze_req = AnalyzeRequest.model_validate(payload)
    except (json.JSONDecodeError, ValueError) as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid request JSON: {exc}",
        ) from exc

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Empty file upload")

    try:
        ocr_service = get_ocr_service()
        ocr_result, images = await ocr_service.extract(
            filename=file.filename or "upload.bin",
            content=content,
            content_type=file.content_type,
            document_type_hint=None,
            extract_fields=analyze_req.extract_fields,
        )
        return await _run_recommendation(
            request=analyze_req,
            ocr_text=ocr_result.full_text,
            fields=ocr_result.fields,
            images=images,
            document_type_hint=(
                ocr_result.document_type.value if ocr_result.document_type else None
            ),
            ocr_result=ocr_result,
        )
    except CloudflareAIError as exc:
        raise _cloudflare_http_error(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/v1/general", response_model=GeneralResponse)
async def general_analyze(
    request: str = Form(
        ...,
        description="JSON string of GeneralRequest (purpose required; text optional if file given)",
    ),
    file: UploadFile | None = File(default=None),
) -> GeneralResponse:
    """
    General-purpose endpoint for any domain.

    Upload a file and/or put `text` inside `request` JSON, set `purpose`
    (what you want suggested/decided), and get structured Clef signals plus
    a long-form suggestion.
    """
    try:
        payload = json.loads(request)
        general_req = GeneralRequest.model_validate(payload)
    except (json.JSONDecodeError, ValueError) as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid request JSON: {exc}",
        ) from exc

    try:
        return await _run_general(general_req, file=file)
    except CloudflareAIError as exc:
        raise _cloudflare_http_error(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/v1/general/text", response_model=GeneralResponse)
async def general_from_text(body: GeneralRequest) -> GeneralResponse:
    """Same as /general but JSON-only (no file upload). `text` should be provided."""
    if not (body.text or "").strip():
        raise HTTPException(
            status_code=400,
            detail="Field 'text' is required for /api/v1/general/text",
        )
    try:
        return await _run_general(body, file=None)
    except CloudflareAIError as exc:
        raise _cloudflare_http_error(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


async def _run_general(
    request: GeneralRequest,
    *,
    file: UploadFile | None,
) -> GeneralResponse:
    ocr_result: OcrResult | None = None
    images: list[tuple[bytes, str]] = []
    source_text = request.text or ""

    if file is not None:
        content = await file.read()
        if not content:
            raise HTTPException(status_code=400, detail="Empty file upload")
        ocr_result, images = await get_ocr_service().extract(
            filename=file.filename or "upload.bin",
            content=content,
            content_type=file.content_type,
            document_type_hint=request.document_type_hint,
            extract_fields=request.extract_fields,
        )
        if (ocr_result.full_text or "").strip():
            source_text = ocr_result.full_text
        elif request.text:
            source_text = request.text
    elif request.extract_fields and (request.text or "").strip():
        extracted = await get_field_service().extract(
            request.text,
            document_type=request.document_type_hint or "auto",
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
                value=str(extracted.get("document_type") or request.document_type_hint or "other")
            ),
        )

    if not (source_text or "").strip() and file is None:
        raise ValueError("Provide non-empty 'text' and/or upload a file")

    return await get_general_service().run(
        request=request,
        source_text=source_text,
        ocr_result=ocr_result,
        images=images,
    )


async def _run_recommendation(
    *,
    request: AnalyzeRequest,
    ocr_text: str,
    fields: dict[str, Any] | None,
    images: list[tuple[bytes, str]],
    document_type_hint: str | None,
    ocr_result: OcrResult | None,
) -> AnalyzeResponse:
    if not (ocr_text or "").strip() and request.task.value != "custom":
        if ocr_result is not None:
            ocr_result.warnings = list(ocr_result.warnings) + [
                "Extracted text empty — recommendation quality will be poor"
            ]

    recommend_service = get_recommend_service()
    recommendation, raw_answers, skill_meta, normalized = await recommend_service.recommend(
        request=request,
        ocr_text=ocr_text,
        fields=fields,
        images=images,
        document_type_hint=document_type_hint,
    )

    # Enrich document_type from Clef if present
    if ocr_result is not None and "document_type" in normalized:
        choice = normalized["document_type"]
        value = choice.get("value")
        probs = choice.get("probabilities")
        if value:
            ocr_result.document_type = DocumentTypeResult(
                value=str(value),
                probability=(probs or {}).get(str(value)) if isinstance(probs, dict) else None,
                probabilities=probs if isinstance(probs, dict) else None,
            )

    pages = (
        [(p.page, p.markdown) for p in ocr_result.pages]
        if ocr_result is not None
        else None
    )
    explanation = await get_explain_service().explain(
        recommendation=recommendation,
        answers=normalized,
        skill_meta=skill_meta,
        ocr_text=ocr_text,
        pages=pages,
        lang=request.lang,
        use_llm=request.explain,
        context=request.context,
    )

    return AnalyzeResponse(
        ocr=ocr_result,
        recommendation=recommendation,
        explanation=explanation,
        raw_answers=raw_answers,
    )


def _cloudflare_http_error(exc: CloudflareAIError) -> HTTPException:
    status = 429 if exc.status_code == 429 else 502
    return HTTPException(
        status_code=status,
        detail={
            "message": str(exc),
            "cloudflare_status": exc.status_code,
        },
    )
