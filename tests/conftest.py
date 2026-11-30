from __future__ import annotations

import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.api.deps import reset_singletons
from app.config import get_settings
from app.main import app


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "test-account")
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "test-token")
    monkeypatch.setenv("CLAIRIC_MODEL", "clairic")
    monkeypatch.setenv("TEXT_LLM_MODEL", "@cf/zai-org/glm-4.7-flash")
    monkeypatch.setenv("CLEF_MODEL", "clef")
    # Keep unit tests on Cloudflare mocks unless a test opts into Gemini
    monkeypatch.setenv("DEFAULT_PROVIDER", "cloudflare")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("GOOGLE_API_KEY", "")
    reset_singletons()
    yield
    reset_singletons()


@pytest.fixture
def client() -> TestClient:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def sample_png_bytes() -> bytes:
    img = Image.new("RGB", (400, 200), color=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture
def settings():
    return get_settings()
