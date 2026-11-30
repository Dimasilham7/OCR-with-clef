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

    cloudflare_account_id: str = Field(default="", alias="CLOUDFLARE_ACCOUNT_ID")
    cloudflare_api_token: str = Field(default="", alias="CLOUDFLARE_API_TOKEN")

    # System One: extract (read)
    clairic_model: str = Field(default="clairic", alias="CLAIRIC_MODEL")

    # System One: decide
    clef_model: str = Field(default="clef", alias="CLEF_MODEL")

    # Optional System Two narrative for "why" explanations only
    text_llm_model: str = Field(
        default="@cf/zai-org/glm-4.7-flash",
        alias="TEXT_LLM_MODEL",
    )

    max_pdf_pages: int = Field(default=4, alias="MAX_PDF_PAGES")
    cloudflare_timeout: float = Field(default=120.0, alias="CLOUDFLARE_TIMEOUT")

    # Provider: cloudflare | gemini (OAuth via Antigravity CLI `agy`)
    default_provider: str = Field(default="cloudflare", alias="DEFAULT_PROVIDER")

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

    def resolved_gemini_api_key(self) -> str:
        if not self.gemini_allow_api_key:
            return ""
        return (self.gemini_api_key or self.google_api_key or "").strip()

    @property
    def clairic_model_id(self) -> str:
        name = (self.clairic_model or "clairic").strip()
        if name.startswith("@cf/"):
            return name
        return f"@cf/cloudflare/{name}"

    @property
    def clairic_selector(self) -> str:
        name = (self.clairic_model or "clairic").strip()
        if name.startswith("@cf/cloudflare/"):
            return name.rsplit("/", 1)[-1]
        if name.startswith("@cf/"):
            return name.rsplit("/", 1)[-1]
        # allow clairic / clairic-flash
        return name if name in {"clairic", "clairic-flash"} else "clairic"

    @property
    def clef_model_id(self) -> str:
        name = (self.clef_model or "clef").strip()
        if name.startswith("@cf/"):
            return name
        return f"@cf/cloudflare/{name}"

    @property
    def clef_selector(self) -> str:
        name = (self.clef_model or "clef").strip()
        if name.startswith("@cf/cloudflare/"):
            return name.rsplit("/", 1)[-1]
        if name.startswith("@cf/"):
            return name.rsplit("/", 1)[-1]
        return name


@lru_cache
def get_settings() -> Settings:
    return Settings()
