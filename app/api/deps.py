from __future__ import annotations

from functools import lru_cache

from app.clients.cloudflare import CloudflareAIClient
from app.config import Settings, get_settings
from app.services.explain import ExplanationService
from app.services.fields import FieldExtractionService
from app.services.general import GeneralService
from app.services.ocr import OcrService
from app.services.recommend import RecommendationService


@lru_cache
def get_client() -> CloudflareAIClient:
    return CloudflareAIClient(get_settings())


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


def reset_singletons() -> None:
    """Test helper to clear cached client/settings."""
    get_client.cache_clear()
    get_settings.cache_clear()
