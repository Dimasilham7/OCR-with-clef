from __future__ import annotations

import json

import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("bridge", Path(__file__).resolve().parents[1] / "hca_bridge" / "bridge.py")
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)

JOB = {
    "candidate_id": "c1",
    "job_requirement": {"position": "Backend", "must_skills": "Java, PostgreSQL", "nice_skills": "Docker",
                        "min_exp": 3, "min_edu": "S1"},
    "standard": {"weights": {"Must-have Skills": 40, "Nice-to-have Skills": 20, "Experience": 25, "Education": 15},
                 "threshold": 70},
}


def test_build_request_splits_skills():
    req, must, nice = bridge.build_request(JOB)
    assert must == ["Java", "PostgreSQL"] and nice == ["Docker"]
    assert req["requirements"] == ["Java", "PostgreSQL", "Docker"]
    assert req["task"] == "skill_match" and req["provider"] == "claude"


def test_map_result_weighted_score():
    resp = {
        "recommendation": {
            "decision": "consider",
            "matched_skills": ["Java", "Docker"],
            "missing_skills": ["PostgreSQL"],
            "details": {
                "skill_java": {"skill": "Java", "probability": 0.9},
                "skill_postgresql": {"skill": "PostgreSQL", "probability": 0.1},
                "skill_docker": {"skill": "Docker", "probability": 0.8},
                "meets_min_experience": {"type": "noul", "probability": 0.6},
                "relevant_education": {"type": "noul", "probability": 1.0},
                "calibration": {"samples": 1, "agreement": 1.0},
            },
        },
        "raw_answers": {"experience_level": {"score": 2}},
        "explanation": {"summary": "Cocok sebagian.", "strengths": ["Java"]},
        "ocr": {"method": "claude_cli", "warnings": []},
    }
    a, score = bridge.map_result(resp, ["Java", "PostgreSQL"], ["Docker"], JOB)
    groups = {c["group"]: c["score"] for c in a["criteria"]}
    assert groups == {"Must-have Skills": 50, "Nice-to-have Skills": 80, "Experience": 55, "Education": 100}
    assert score == round((40 * 50 + 20 * 80 + 25 * 55 + 15 * 100) / 100)
    assert a["recommendation"] == "consider" and a["missing_requirements"] == ["PostgreSQL"]


def test_build_request_skips_llm_read():
    req, _, _ = bridge.build_request(JOB)
    assert req["extract_fields"] is False


def test_quota_exhausted_requeues_instead_of_failing(monkeypatch, tmp_path):
    moves: list[list[str]] = []

    def fake_sudo(args, *, data=None, check=True):
        moves.append(list(args))
        return b""

    monkeypatch.setattr(bridge, "sudo", fake_sudo)
    monkeypatch.setattr(bridge, "read_bytes", lambda path: json.dumps({**JOB, "cv_text": "Java dev"}).encode())
    monkeypatch.setattr(bridge, "LOG_DIR", tmp_path)

    def over_quota(*a, **k):
        raise bridge.OcrHttpError(429, '{"detail":{"code":"cv_daily_limit"}}')

    monkeypatch.setattr(bridge, "http", over_quota)
    assert bridge.process("c1.json") is False
    assert ["mv", f"{bridge.Q}/processing/c1.json", f"{bridge.Q}/queue/c1.json"] in moves
    assert not any("results" in " ".join(m) for m in moves)  # no failed result written


def test_map_result_uses_model_explanation():
    resp = {"recommendation": {"decision": "consider", "matched_skills": ["Java"], "missing_skills": [], "details": {}},
            "explanation": {"summary": "ok", "strengths": ["Java 5 th"], "gaps": ["K8s"], "next_steps": ["Tes"],
                            "evidence": [{"quote": "Java dev", "criterion": "Java"}]}}
    a, _ = bridge.map_result(resp, ["Java"], [], JOB)
    assert a["strengths"] == ["Java 5 th"] and a["gaps"] == ["K8s"] and a["next_steps"] == ["Tes"]
    assert a["evidence"] == [{"quote": "Java dev", "criterion": "Java"}]
