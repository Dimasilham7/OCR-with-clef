from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[1]

# Pipeline stages a model can be routed to:
#   extract — read / transcribe the document (cheap model is enough)
#   decide  — answer the scoring questions (and, for one-sample runs, write the explanation)
#   suggest — long-form advice / explanation text
STAGES = ("extract", "decide", "suggest")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    # Provider: gemini (OAuth via Antigravity CLI `agy`) or claude (Claude Code CLI login).
    default_provider: str = Field(default="gemini", alias="DEFAULT_PROVIDER")

    # API key disabled by default (leak risk). Enable only with GEMINI_ALLOW_API_KEY=true
    gemini_api_key: str = Field(default="", alias="GEMINI_API_KEY")
    google_api_key: str = Field(default="", alias="GOOGLE_API_KEY")
    gemini_allow_api_key: bool = Field(default=False, alias="GEMINI_ALLOW_API_KEY")

    antigravity_cli_path: str = Field(default="agy", alias="ANTIGRAVITY_CLI_PATH")
    gemini_cli_path: str = Field(default="gemini", alias="GEMINI_CLI_PATH")
    gemini_model: str = Field(default="", alias="GEMINI_MODEL")
    # Per-stage Gemini models. These win over GEMINI_MODEL (only a fallback for an empty
    # stage), so an old .env with GEMINI_MODEL=...-xhigh no longer runs every step at XHigh.
    gemini_model_extract: str = Field(default="gemini-4-hydrogen-low", alias="GEMINI_MODEL_EXTRACT")
    gemini_model_decide: str = Field(default="gemini-4-hydrogen-medium", alias="GEMINI_MODEL_DECIDE")
    gemini_model_suggest: str = Field(default="gemini-4-hydrogen-medium", alias="GEMINI_MODEL_SUGGEST")
    gemini_effort_extract: str = Field(default="low", alias="GEMINI_EFFORT_EXTRACT")
    gemini_effort_decide: str = Field(default="medium", alias="GEMINI_EFFORT_DECIDE")
    gemini_effort_suggest: str = Field(default="medium", alias="GEMINI_EFFORT_SUGGEST")
    gemini_samples: int = Field(default=5, alias="GEMINI_SAMPLES", ge=1, le=7)
    gemini_timeout: float = Field(default=180.0, alias="GEMINI_TIMEOUT")
    google_cloud_project: str = Field(default="", alias="GOOGLE_CLOUD_PROJECT")

    # Claude Code CLI (`claude -p`) — login of the OS user that runs the API, no API key
    claude_cli_path: str = Field(default="claude", alias="CLAUDE_CLI_PATH")
    claude_model: str = Field(default="sonnet", alias="CLAUDE_MODEL")
    # Per-stage routing: reading a CV is cheap work (Haiku); scoring + advice use CLAUDE_MODEL.
    claude_model_extract: str = Field(default="haiku", alias="CLAUDE_MODEL_EXTRACT")
    # Explicit defaults: CLAUDE_MODEL is only a fallback for an empty stage, so an old .env
    # with CLAUDE_MODEL=opus does not silently move scoring/advice to Opus.
    claude_model_decide: str = Field(default="sonnet", alias="CLAUDE_MODEL_DECIDE")
    claude_model_suggest: str = Field(default="sonnet", alias="CLAUDE_MODEL_SUGGEST")
    # Per-stage effort (low|medium|high|xhigh|max). Always sent: an empty value would fall
    # back to the personal effort setting of whoever runs the API (e.g. xhigh).
    claude_effort_extract: str = Field(default="low", alias="CLAUDE_EFFORT_EXTRACT")
    claude_effort_decide: str = Field(default="medium", alias="CLAUDE_EFFORT_DECIDE")
    claude_effort_suggest: str = Field(default="medium", alias="CLAUDE_EFFORT_SUGGEST")
    claude_samples: int = Field(default=1, alias="CLAUDE_SAMPLES", ge=1, le=7)
    claude_timeout: float = Field(default=300.0, alias="CLAUDE_TIMEOUT")

    # Daily CV quota (analyze / recommend / MCP analyze_cv). 0 or less = unlimited.
    cv_daily_limit: int = Field(default=40, alias="CV_DAILY_LIMIT")
    cv_quota_file: str = Field(default="", alias="CV_QUOTA_FILE")
    # The quota day starts at 00:00 in this UTC offset (7 = WIB / Asia/Jakarta)
    cv_quota_utc_offset_hours: float = Field(default=7.0, alias="CV_QUOTA_UTC_OFFSET_HOURS")

    def resolved_gemini_api_key(self) -> str:
        if not self.gemini_allow_api_key:
            return ""
        return (self.gemini_api_key or self.google_api_key or "").strip()

    def gemini_model_for(self, stage: str | None) -> str:
        staged = getattr(self, f"gemini_model_{stage}", "") if stage in STAGES else ""
        return (staged or self.gemini_model or "").strip()

    def gemini_effort_for(self, stage: str | None) -> str:
        staged = getattr(self, f"gemini_effort_{stage}", "") if stage in STAGES else ""
        return (staged or "medium").strip()

    def gemini_routing(self) -> dict[str, dict[str, str]]:
        return {
            s: {"model": self.gemini_model_for(s), "effort": self.gemini_effort_for(s)} for s in STAGES
        }

    def claude_model_for(self, stage: str | None) -> str:
        staged = getattr(self, f"claude_model_{stage}", "") if stage in STAGES else ""
        return (staged or self.claude_model or "").strip()

    def claude_effort_for(self, stage: str | None) -> str:
        staged = getattr(self, f"claude_effort_{stage}", "") if stage in STAGES else ""
        return (staged or "medium").strip()

    def claude_routing(self) -> dict[str, dict[str, str]]:
        return {
            s: {"model": self.claude_model_for(s), "effort": self.claude_effort_for(s)} for s in STAGES
        }

    def resolved_cv_quota_file(self) -> Path:
        raw = (self.cv_quota_file or "").strip()
        return Path(raw) if raw else REPO_ROOT / "var" / "cv_quota.json"


@lru_cache
def get_settings() -> Settings:
    return Settings()
