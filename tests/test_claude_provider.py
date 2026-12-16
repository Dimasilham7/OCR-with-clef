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
    extract_cmd, decide_cmd = fake_claude.calls
    # routing: reading the CV is Haiku at low effort, scoring is Sonnet
    assert extract_cmd[extract_cmd.index("--model") + 1] == "haiku"
    assert extract_cmd[extract_cmd.index("--effort") + 1] == "low"
    assert decide_cmd[decide_cmd.index("--model") + 1] == "sonnet"
    for cmd in fake_claude.calls:
        # no default tool set / MCP servers (~34k tokens per call), and no tools for text prompts
        assert "--strict-mcp-config" in cmd
        assert cmd[cmd.index("--tools") + 1] == ""


def test_claude_one_call_scores_and_explains(client, fake_claude, monkeypatch):
    from tests.conftest import _decide

    async def runner(cmd, cwd, env, timeout):
        fake_claude.calls.append(list(cmd))
        body = {**_decide(), "_explanation": {
            "summary": "Kuat di Python.", "strengths": ["Python 5 tahun"], "gaps": ["Docker"],
            "risks": ["Belum ada sertifikasi"], "next_steps": ["Tes Docker"],
            "evidence": [{"quote": "Backend Developer Python", "criterion": "Python"}]}}
        return 0, json.dumps({"type": "result", "is_error": False, "result": json.dumps(body)}), ""

    monkeypatch.setattr(fake_claude, "_runner", runner)
    resp = client.post(
        "/api/v1/recommend",
        json={"text": "Backend Developer Python di PT X", "requirements": ["Python", "Docker"],
              "provider": "claude", "explain": True, "extract_fields": False},
    )
    assert resp.status_code == 200, resp.text
    # text given + extract_fields False -> no read call; scores + explanation in ONE Sonnet call
    assert len(fake_claude.calls) == 1
    assert resp.json()["ocr"]["method"] == "local_text"
    expl = resp.json()["explanation"]
    assert expl["gaps"] == ["Docker"] and expl["next_steps"] == ["Tes Docker"]
    assert expl["evidence"][0]["criterion"] == "Python"


def test_claude_separate_explain_when_models_differ(client, fake_claude, monkeypatch):
    monkeypatch.setattr(fake_claude.settings, "claude_model_suggest", "opus")
    resp = client.post(
        "/api/v1/recommend",
        json={"text": "Python dev", "requirements": ["Python"], "provider": "claude",
              "explain": True, "extract_fields": False},
    )
    assert resp.status_code == 200, resp.text
    decide_cmd, explain_cmd = fake_claude.calls
    assert decide_cmd[decide_cmd.index("--model") + 1] == "sonnet"
    assert explain_cmd[explain_cmd.index("--model") + 1] == "opus"
    assert resp.json()["explanation"]["summary"]


def test_settings_stage_models():
    from app.config import Settings

    s = Settings(CLAUDE_MODEL="sonnet")
    assert s.claude_model_for("extract") == "haiku"
    assert s.claude_model_for("decide") == "sonnet"
    assert s.claude_model_for("suggest") == "sonnet"
    g = Settings(GEMINI_MODEL="g-xhigh", GEMINI_MODEL_EXTRACT="g-low")
    assert g.gemini_model_for("extract") == "g-low" and g.gemini_model_for("decide") == "g-xhigh"


def test_analyze_scan_attaches_file_for_claude(client, fake_claude, sample_png_bytes):
    resp = client.post(
        "/api/v1/analyze",
        files={"file": ("cv.png", sample_png_bytes, "image/png")},
        data={"request": json.dumps({"requirements": ["Python"], "provider": "claude", "explain": False})},
    )
    assert resp.status_code == 200, resp.text
    extract_cmd = fake_claude.calls[0]
    extract_prompt = extract_cmd[extract_cmd.index("-p") + 1]
    assert "cv.png" in extract_prompt and "Read tool" in extract_prompt
    assert extract_cmd[extract_cmd.index("--tools") + 1] == "Read"  # only scans get a tool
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


def test_personal_settings_cannot_change_model_or_effort(client, fake_claude, monkeypatch):
    """A colleague's machine with Opus / xhigh configured must still get the .env routing."""
    monkeypatch.setenv("ANTHROPIC_DEFAULT_SONNET_MODEL", "claude-opus-5-5")  # remaps `sonnet` -> Opus
    monkeypatch.setenv("CLAUDE_CODE_EFFORT_LEVEL", "xhigh")
    envs: list[dict] = []
    original = fake_claude._runner

    async def runner(cmd, cwd, env, timeout):
        envs.append(env)
        return await original(cmd, cwd, env, timeout)

    monkeypatch.setattr(fake_claude, "_runner", runner)
    resp = client.post("/api/v1/recommend", json={"text": "Python dev", "requirements": ["Python"],
                                                  "provider": "claude", "explain": True})
    assert resp.status_code == 200, resp.text
    efforts = {}
    for cmd in fake_claude.calls:
        assert cmd[cmd.index("--setting-sources") + 1] == "project"  # skip user settings
        efforts[cmd[cmd.index("--model") + 1]] = cmd[cmd.index("--effort") + 1]
    assert efforts == {"haiku": "low", "sonnet": "medium"}
    for env in envs:
        assert "ANTHROPIC_DEFAULT_SONNET_MODEL" not in env and "CLAUDE_CODE_EFFORT_LEVEL" not in env


def test_empty_effort_in_env_file_still_medium(monkeypatch):
    from app.config import Settings

    s = Settings(CLAUDE_EFFORT_DECIDE="", CLAUDE_EFFORT_SUGGEST="")
    assert s.claude_effort_for("decide") == "medium" and s.claude_effort_for("suggest") == "medium"
    assert s.claude_routing()["extract"] == {"model": "haiku", "effort": "low"}


def test_actual_model_is_reported_and_mismatch_flagged(client, fake_claude, monkeypatch):
    async def runner(cmd, cwd, env, timeout):
        fake_claude.calls.append(list(cmd))
        from tests.conftest import _decide
        return 0, json.dumps({"type": "result", "is_error": False, "result": json.dumps(_decide()),
                              "total_cost_usd": 0.5, "modelUsage": {"claude-opus-5-5": {}}}), ""

    monkeypatch.setattr(fake_claude, "_runner", runner)
    resp = client.post("/api/v1/recommend", json={"text": "Python dev", "requirements": ["Python"],
                                                  "provider": "claude", "explain": False,
                                                  "extract_fields": False})
    calls = resp.json()["recommendation"]["details"]["llm_calls"]
    assert calls == [{"stage": "decide", "requested_model": "sonnet", "effort": "medium",
                      "actual_models": ["claude-opus-5-5"], "cost_usd": 0.5, "model_mismatch": True}]


def test_health_shows_claude_routing(client):
    routing = client.get("/health").json()["claude_routing"]
    assert routing["extract"]["model"] == "haiku" and routing["decide"]["effort"] == "medium"
