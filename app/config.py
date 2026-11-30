from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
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
