from __future__ import annotations

import json


def test_health(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["default_provider"] == "gemini"
    assert "cloudflare_configured" not in body


def test_root_lists_providers(client):
    assert client.get("/").json()["providers"] == ["gemini", "claude"]


def test_cloudflare_provider_rejected(client, fake_gemini):
    resp = client.post(
        "/api/v1/recommend",
        json={"text": "Nama: Budi", "requirements": ["Python"], "provider": "cloudflare"},
    )
    assert resp.status_code == 422  # not a valid Provider enum value anymore


def test_recommend_endpoint(client, fake_gemini):
    payload = {
        "task": "skill_match",
        "context": "Backend Engineer min 3 tahun",
        "requirements": ["Python", "Docker"],
        "threshold": 0.6,
        "explain": True,
        "lang": "id",
        "text": "Nama: Budi\nPengalaman: Backend Developer Python di PT X.\nSkills: Python, FastAPI.",
    }
    resp = client.post("/api/v1/recommend", json=payload)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    rec = body["recommendation"]
    assert rec["decision"] == "consider"
    assert "Python" in rec["matched_skills"]
    assert "Docker" in rec["missing_skills"]
    assert rec["details"]["provider"] == "gemini"
    assert body["explanation"]["summary"]
    assert "_calibration" in body["raw_answers"]


def test_ocr_endpoint_image(client, fake_gemini, sample_png_bytes):
    resp = client.post(
        "/api/v1/ocr",
        files={"file": ("cv.png", sample_png_bytes, "image/png")},
        data={"document_type_hint": "cv"},
    )
    assert resp.status_code == 200, resp.text
    ocr = resp.json()["ocr"]
    assert ocr["fields"]["name"] == "Budi Santoso"
    assert "Python" in ocr["full_text"]


def test_analyze_endpoint(client, fake_gemini, sample_png_bytes):
    request = {
        "task": "skill_match",
        "context": "Backend Engineer",
        "requirements": ["Python"],
        "explain": False,
        "lang": "id",
    }
    resp = client.post(
        "/api/v1/analyze",
        files={"file": ("cv.png", sample_png_bytes, "image/png")},
        data={"request": json.dumps(request)},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ocr"]["full_text"]
    assert "Python" in body["recommendation"]["matched_skills"]


def test_analyze_invalid_json(client, sample_png_bytes):
    resp = client.post(
        "/api/v1/analyze",
        files={"file": ("cv.png", sample_png_bytes, "image/png")},
        data={"request": "{not json"},
    )
    assert resp.status_code == 400
