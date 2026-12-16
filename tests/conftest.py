from __future__ import annotations

import io
import json

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.api import deps
from app.api.deps import reset_singletons
from app.clients.gemini_cli import GeminiCliClient
from app.config import get_settings
from app.main import app


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch, tmp_path):
    monkeypatch.setenv("CV_QUOTA_FILE", str(tmp_path / "cv_quota.json"))
    monkeypatch.setenv("CV_DAILY_LIMIT", "40")
    for var in ("CLAUDE_MODEL", "CLAUDE_MODEL_EXTRACT", "CLAUDE_MODEL_DECIDE", "CLAUDE_MODEL_SUGGEST",
                "CLAUDE_SAMPLES", "CLAUDE_EFFORT_EXTRACT", "CLAUDE_EFFORT_DECIDE", "CLAUDE_EFFORT_SUGGEST",
                "GEMINI_MODEL", "GEMINI_MODEL_EXTRACT", "GEMINI_MODEL_DECIDE", "GEMINI_MODEL_SUGGEST",
                "GEMINI_EFFORT_EXTRACT", "GEMINI_EFFORT_DECIDE", "GEMINI_EFFORT_SUGGEST"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("DEFAULT_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_SAMPLES", "2")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("GOOGLE_API_KEY", "")
    reset_singletons()
    yield
    reset_singletons()


def _cv_extract() -> dict:
    return {
        "name": "Budi Santoso",
        "skills": ["Python", "FastAPI"],
        "document_type": "cv",
        "body_text": "Backend Developer Python di PT X. Skills: Python, FastAPI.",
        "header_text": "Budi Santoso",
        "experience": ["Backend Developer Python di PT X"],
        "education": ["S1 Informatika"],
    }


def _decide() -> dict:
    return {
        "document_type": {"choice": "cv"},
        "skill_python": 0.92,
        "skill_docker": 0.1,
        "decision": {"choice": "consider"},
        "overall_fit": {"score": 2.0},
        "meets_min_experience": 0.4,
        "best_option": {"choice": "self_hosted"},
        "check_butuh_gpu": 0.2,
        "content_sufficient": 0.9,
    }


def _suggestion() -> dict:
    return {
        "title": "Saran",
        "summary": "Kandidat cukup kuat di Python.",
        "long_text": "## Detail\nPython kuat, Docker belum ada.",
        "action_items": ["Interview teknis", "Cek Docker"],
        "sections": [{"heading": "Risiko", "content": "Docker belum terbukti"}],
    }


async def fake_agy_runner(cmd, cwd, env, timeout):
    """Stand-in for the Gemini CLI: routes by prompt content."""
    prompt = cmd[cmd.index("-p") + 1] if "-p" in cmd else ""
    if "extraction engine" in prompt or "Schema:" in prompt:
        body = _cv_extract()
    elif "decision model" in prompt or "QUESTIONS" in prompt:
        body = _decide()
    else:
        body = _suggestion()
    return 0, json.dumps({"response": json.dumps(body)}), ""


@pytest.fixture
def fake_gemini(monkeypatch: pytest.MonkeyPatch):
    client = GeminiCliClient(get_settings(), runner=fake_agy_runner)

    def fake_get_client():
        return client

    fake_get_client.cache_clear = lambda: None  # reset_singletons() calls this
    monkeypatch.setattr(deps, "get_gemini_client", fake_get_client)
    return client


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


async def fake_claude_runner(cmd, cwd, env, timeout):
    """Stand-in for `claude -p --output-format json`: routes by prompt content."""
    prompt = cmd[cmd.index("-p") + 1]
    if "extraction engine" in prompt or "Schema:" in prompt:
        body = _cv_extract()
    elif "decision model" in prompt or "QUESTIONS" in prompt:
        body = _decide()
    else:
        body = _suggestion()
    return 0, json.dumps({"type": "result", "is_error": False, "result": json.dumps(body)}), ""


@pytest.fixture
def fake_claude(monkeypatch: pytest.MonkeyPatch):
    from app.clients.claude_cli import ClaudeCliClient

    calls: list[list[str]] = []

    async def runner(cmd, cwd, env, timeout):
        calls.append(list(cmd))
        return await fake_claude_runner(cmd, cwd, env, timeout)

    client = ClaudeCliClient(get_settings(), runner=runner)
    client.calls = calls

    def fake_get_client():
        return client

    fake_get_client.cache_clear = lambda: None
    monkeypatch.setattr(deps, "get_claude_client", fake_get_client)
    return client
