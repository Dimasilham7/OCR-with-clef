from __future__ import annotations

from functools import lru_cache
from typing import Any

from app.clients.antigravity_cli import AntigravityCliClient
from app.clients.cloudflare import CloudflareAIClient
from app.clients.gemini import GeminiClient
from app.clients.gemini_cli import GeminiCliClient
from app.config import get_settings
from app.schemas import Provider
from app.services.explain import ExplanationService
from app.services.fields import FieldExtractionService
from app.services.general import GeneralService
from app.services.gemini_pipeline import GeminiPipeline
from app.services.ocr import OcrService
from app.services.recommend import RecommendationService


@lru_cache
def get_client() -> CloudflareAIClient:
    return CloudflareAIClient(get_settings())


@lru_cache
def get_gemini_client() -> Any:
    """
    Gemini provider auth order (no key leak by default):
    1) Antigravity CLI `agy` (Google OAuth — official replacement for gemini CLI)
    2) Legacy Gemini CLI (only if Workspace Code Assist Standard/Enterprise still works)
    3) API key only when GEMINI_ALLOW_API_KEY=true
    """
    settings = get_settings()

    agy = AntigravityCliClient(settings)
    if agy.binary_available():
        # Prefer agy even before login so health/errors point to OAuth steps
        if agy.logged_in() or not settings.resolved_gemini_api_key():
            return agy

    gemini_cli = GeminiCliClient(settings)
    if gemini_cli.available():
        return gemini_cli

    if settings.resolved_gemini_api_key():
        return GeminiClient(settings)

    # Default: return agy client so missing-login errors are actionable
    return agy


def get_ocr_service() -> OcrService:
    return OcrService(get_client(), get_settings())


def get_field_service() -> FieldExtractionService:
    return FieldExtractionService(get_client())


def get_recommend_service() -> RecommendationService:
    return RecommendationService(get_client())


def get_explain_service() -> ExplanationService:
    return ExplanationService(get_client())


def get_general_service() -> GeneralService:
    return GeneralService(get_client())


def get_gemini_pipeline() -> GeminiPipeline:
    return GeminiPipeline(get_gemini_client(), get_settings())


def resolve_provider(explicit: Provider | str | None) -> Provider:
    if explicit is None or explicit == "":
        raw = (get_settings().default_provider or "cloudflare").strip().lower()
        return Provider.gemini if raw == "gemini" else Provider.cloudflare
    if isinstance(explicit, Provider):
        return explicit
    raw = str(explicit).strip().lower()
    return Provider.gemini if raw == "gemini" else Provider.cloudflare


def reset_singletons() -> None:
    """Test helper to clear cached client/settings."""
    get_client.cache_clear()
    get_gemini_client.cache_clear()
    get_settings.cache_clear()
