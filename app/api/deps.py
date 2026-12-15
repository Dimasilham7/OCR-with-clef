from __future__ import annotations

from functools import lru_cache
from typing import Any

from app.clients.antigravity_cli import AntigravityCliClient
from app.clients.claude_cli import ClaudeCliClient
from app.clients.gemini import GeminiClient
from app.clients.gemini_cli import GeminiCliClient
from app.config import get_settings
from app.schemas import Provider
from app.services.cv_quota import CvQuota
from app.services.gemini_pipeline import GeminiPipeline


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


@lru_cache
def get_claude_client() -> ClaudeCliClient:
    """Claude Code CLI using the Claude login of the OS user running the API."""
    return ClaudeCliClient(get_settings())


@lru_cache
def get_cv_quota() -> CvQuota:
    """Daily CV quota shared by the API and the MCP server (CV_DAILY_LIMIT, default 40)."""
    settings = get_settings()
    return CvQuota(
        settings.resolved_cv_quota_file(),
        settings.cv_daily_limit,
        settings.cv_quota_utc_offset_hours,
    )


def get_pipeline(provider: Provider | str | None = None) -> GeminiPipeline:
    """Pipeline for the requested provider (default from DEFAULT_PROVIDER)."""
    resolved = resolve_provider(provider)
    client = get_claude_client() if resolved == Provider.claude else get_gemini_client()
    return GeminiPipeline(client, get_settings())


def get_gemini_pipeline() -> GeminiPipeline:
    """Backward-compatible name: pipeline for the default provider."""
    return get_pipeline(None)


def resolve_provider(explicit: Provider | str | None) -> Provider:
    """Served providers: gemini, claude. Anything else is rejected."""
    raw = explicit.value if isinstance(explicit, Provider) else (explicit or "")
    raw = str(raw).strip().lower() or (get_settings().default_provider or "gemini").strip().lower()
    try:
        return Provider(raw)
    except ValueError:
        raise ValueError(
            f"Unsupported provider '{raw}'. Available: {', '.join(p.value for p in Provider)}"
        ) from None


def reset_singletons() -> None:
    """Test helper to clear cached client/settings."""
    get_gemini_client.cache_clear()
    get_claude_client.cache_clear()
    get_cv_quota.cache_clear()
    get_settings.cache_clear()
