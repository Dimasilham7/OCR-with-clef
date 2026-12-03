from __future__ import annotations

import json

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app import __version__
from app.api.deps import get_claude_client, get_gemini_client, get_pipeline, resolve_provider
from app.clients.gemini_cli import GeminiCliError
from app.config import get_settings
from app.schemas import (
    AnalyzeRequest,
    AnalyzeResponse,
    ExplanationResult,
    GeneralRequest,
    GeneralResponse,
    HealthResponse,
    RecommendRequest,
)
from app.services.questions import QuestionBuilder
from app.services.recommend import RecommendationService, normalize_answers

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    settings = get_settings()
    return HealthResponse(
        status="ok",
        version=__version__,
        gemini_cli_available=get_gemini_client().available(),
        claude_cli_available=get_claude_client().available(),
        default_provider=(settings.default_provider or "gemini").strip().lower(),
    )


@router.post("/api/v1/ocr", response_model=AnalyzeResponse)
async def ocr_only(
    file: UploadFile = File(...),
    document_type_hint: str | None = Form(default=None),
    provider: str | None = Form(default=None),
) -> AnalyzeResponse:
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Empty file upload")
    try:
        resolve_provider(provider)
        ocr_result = await get_pipeline(provider).extract(
            filename=file.filename or "upload.bin",
            content=content,
            document_type_hint=document_type_hint or "auto",
        )
        return AnalyzeResponse(ocr=ocr_result)
    except GeminiCliError as exc:
        raise _gemini_http_error(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/v1/recommend", response_model=AnalyzeResponse)
async def recommend_only(body: RecommendRequest) -> AnalyzeResponse:
    try:
        resolve_provider(body.provider)
        pipeline = get_pipeline(body.provider)
        ocr = await pipeline.extract(
            filename="text.txt",
            text=body.text,
            document_type_hint=body.document_type_hint or "auto",
        )
        builder = QuestionBuilder()
        questions, meta = builder.build(
            task=body.task,
            context=body.context,
            requirements=body.requirements,
            target_roles=body.target_roles,
            custom_questions=body.custom_questions,
            document_type_hint=body.document_type_hint
            or (ocr.document_type.value if ocr.document_type else None),
            include_evidence=True,
        )
        state = builder.build_state(
            ocr_text=ocr.full_text,
            context=body.context,
            requirements=body.requirements,
            target_roles=body.target_roles,
            fields=ocr.fields,
        )
        raw_answers, calibration = await pipeline.decide(questions=questions, state=state)
        recommendation = RecommendationService().aggregate(
            request=body,
            answers=normalize_answers(raw_answers),
            skill_meta=meta,
        )
        recommendation.details = {
            **(recommendation.details or {}),
            "calibration": calibration,
            "provider": pipeline.provider_name,
        }
        explanation = None
        if body.explain:
            sug = await pipeline.suggest_long(
                purpose=body.context or f"HR task {body.task.value}",
                instruction="Explain the recommendation.",
                text=ocr.full_text,
                output_style="analysis",
                lang=body.lang,
                decision=recommendation.model_dump(),
                raw_answers=raw_answers,
            )
            explanation = ExplanationResult(
                summary=((sug.summary or sug.title or "") + "\n\n" + (sug.long_text or ""))[:3000],
                strengths=sug.action_items[:5],
            )
        return AnalyzeResponse(
            ocr=ocr,
            recommendation=recommendation,
            explanation=explanation,
            raw_answers={**raw_answers, "_calibration": calibration},
        )
    except GeminiCliError as exc:
        raise _gemini_http_error(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/v1/analyze", response_model=AnalyzeResponse)
async def analyze(
    file: UploadFile = File(...),
    request: str = Form(..., description="JSON string of AnalyzeRequest"),
) -> AnalyzeResponse:
    try:
        analyze_req = AnalyzeRequest.model_validate(json.loads(request))
    except (json.JSONDecodeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=f"Invalid request JSON: {exc}") from exc

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Empty file upload")
    try:
        resolve_provider(analyze_req.provider)
        return await get_pipeline(analyze_req.provider).analyze(
            request=analyze_req,
            filename=file.filename or "upload.bin",
            content=content,
        )
    except GeminiCliError as exc:
        raise _gemini_http_error(exc) from exc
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
    try:
        general_req = GeneralRequest.model_validate(json.loads(request))
    except (json.JSONDecodeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=f"Invalid request JSON: {exc}") from exc

    content = None
    filename = None
    if file is not None:
        content = await file.read()
        if not content:
            raise HTTPException(status_code=400, detail="Empty file upload")
        filename = file.filename or "upload.bin"
    if content is None and not general_req.text:
        raise HTTPException(status_code=400, detail="Provide non-empty 'text' and/or upload a file")
    return await _run_general(general_req, filename=filename, content=content)


@router.post("/api/v1/general/text", response_model=GeneralResponse)
async def general_from_text(body: GeneralRequest) -> GeneralResponse:
    if not (body.text or "").strip():
        raise HTTPException(status_code=400, detail="Field 'text' is required for /api/v1/general/text")
    return await _run_general(body, filename=None, content=None)


async def _run_general(
    request: GeneralRequest, *, filename: str | None, content: bytes | None
) -> GeneralResponse:
    try:
        resolve_provider(request.provider)
        return await get_pipeline(request.provider).general(
            request=request, filename=filename, content=content
        )
    except GeminiCliError as exc:
        raise _gemini_http_error(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _gemini_http_error(exc: GeminiCliError) -> HTTPException:
    status = exc.status_code or 502
    if status not in {401, 429, 503, 504}:
        status = 502
    return HTTPException(
        status_code=status,
        detail={"message": str(exc), "provider_status": exc.status_code},
    )
