from __future__ import annotations

import asyncio
import json

import pytest

from app.clients.claude_cli import ClaudeCliClient, ClaudeCliError
from app.config import get_settings


def test_recommend_with_claude_provider(client, fake_claude):
    resp = client.post(
        "/api/v1/recommend",
        json={"text": "Nama: Budi. Skills: Python, FastAPI", "requirements": ["Python"], "provider": "claude", "explain": False},
    )
    assert resp.status_code == 200, resp.text
    rec = resp.json()["recommendation"]
    assert rec["details"]["provider"] == "claude"
    assert rec["details"]["calibration"]["samples"] == 1  # CLAUDE_SAMPLES default
    assert resp.json()["ocr"]["method"] == "claude_cli"
    cmd = fake_claude.calls[0]
    assert "--disallowedTools" in cmd and "Bash" in cmd
    assert cmd[cmd.index("--model") + 1] == "sonnet"


def test_analyze_scan_attaches_file_for_claude(client, fake_claude, sample_png_bytes):
    resp = client.post(
        "/api/v1/analyze",
        files={"file": ("cv.png", sample_png_bytes, "image/png")},
        data={"request": json.dumps({"requirements": ["Python"], "provider": "claude", "explain": False})},
    )
    assert resp.status_code == 200, resp.text
    extract_prompt = fake_claude.calls[0][fake_claude.calls[0].index("-p") + 1]
    assert "cv.png" in extract_prompt and "Read tool" in extract_prompt
    assert any("OCR" in w for w in resp.json()["ocr"]["warnings"])


def test_unknown_provider_rejected(client, fake_claude):
    resp = client.post("/api/v1/recommend", json={"text": "x", "provider": "openai"})
    assert resp.status_code == 422


def test_claude_error_result_raises():
    async def runner(cmd, cwd, env, timeout):
        return 1, json.dumps({"type": "result", "is_error": True, "result": "Not logged in · Please run /login"}), ""

    c = ClaudeCliClient(get_settings(), runner=runner)
    with pytest.raises(ClaudeCliError) as exc:
        asyncio.run(c.run("hi"))
    assert exc.value.status_code == 401


def test_health_reports_claude(client):
    body = client.get("/health").json()
    assert "claude_cli_available" in body
