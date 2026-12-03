from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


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
    gemini_samples: int = Field(default=5, alias="GEMINI_SAMPLES", ge=1, le=7)
    gemini_timeout: float = Field(default=180.0, alias="GEMINI_TIMEOUT")
    google_cloud_project: str = Field(default="", alias="GOOGLE_CLOUD_PROJECT")

    # Claude Code CLI (`claude -p`) — login of the OS user that runs the API, no API key
    claude_cli_path: str = Field(default="claude", alias="CLAUDE_CLI_PATH")
    claude_model: str = Field(default="sonnet", alias="CLAUDE_MODEL")
    claude_samples: int = Field(default=1, alias="CLAUDE_SAMPLES", ge=1, le=7)
    claude_timeout: float = Field(default=300.0, alias="CLAUDE_TIMEOUT")

    def resolved_gemini_api_key(self) -> str:
        if not self.gemini_allow_api_key:
            return ""
        return (self.gemini_api_key or self.google_api_key or "").strip()


@lru_cache
def get_settings() -> Settings:
    return Settings()
