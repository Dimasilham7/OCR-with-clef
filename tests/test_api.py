from __future__ import annotations

import json

import respx
from httpx import Response


ACCOUNT = "test-account"
BASE = f"https://api.cloudflare.com/client/v4/accounts/{ACCOUNT}/ai"


def _clairic_cv_answers() -> dict:
    return {
        "document_kind": {
            "type": "text",
            "value": "Curriculum Vitae",
            "confidence": 0.99,
        },
        "name": {"type": "text", "value": "Budi Santoso", "confidence": 0.99},
        "skills": {
            "type": "list",
            "value": ["Python", "FastAPI"],
            "confidence": 0.97,
        },
        "experience": {
            "type": "list",
            "value": ["Backend Developer Python di PT X"],
            "confidence": 0.95,
        },
        "body_text": {
            "type": "text",
            "value": "Backend Developer Python di PT X. Skills: Python, FastAPI.",
            "confidence": 0.9,
        },
        "header_text": {"type": "text", "value": "Budi Santoso", "confidence": 0.9},
        "education": {"type": "list", "value": [], "confidence": 0.8},
        "certifications": {"type": "list", "value": [], "confidence": 0.8},
        "languages": {"type": "list", "value": [], "confidence": 0.8},
        "years_experience": {
            "type": "estimate",
            "value": 3,
            "median": 3,
            "p10": 2,
            "p90": 4,
        },
    }


@respx.mock
def test_health(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["cloudflare_configured"] is True


@respx.mock
def test_recommend_endpoint(client):
    clairic_route = respx.post(f"{BASE}/run/@cf/cloudflare/clairic").mock(
        return_value=Response(
            200,
            json={
                "success": True,
                "result": {
                    "model": "clairic",
                    "answers": _clairic_cv_answers(),
                },
            },
        )
    )
    clef_route = respx.post(f"{BASE}/run/@cf/cloudflare/clef").mock(
        return_value=Response(
            200,
            json={
                "success": True,
                "result": {
                    "model": "clef",
                    "answers": {
                        "skill_python": 0.92,
                        "skill_docker": 0.15,
                        "decision": {
                            "value": "consider",
                            "probabilities": {
                                "strongly_recommend": 0.2,
                                "consider": 0.65,
                                "not_recommended": 0.15,
                            },
                        },
                        "overall_fit": {
                            "score": 2.0,
                            "probabilities": {
                                "0": 0.05,
                                "1": 0.15,
                                "2": 0.5,
                                "3": 0.25,
                                "4": 0.05,
                            },
                        },
                        "meets_min_experience": 0.4,
                        "ev_python_experience": 0.9,
                    },
                },
            },
        )
    )
    llm_route = respx.post(f"{BASE}/run/@cf/zai-org/glm-4.7-flash").mock(
        return_value=Response(
            200,
            json={
                "success": True,
                "result": {
                    "response": json.dumps(
                        {
                            "summary": "Kandidat cocok dipertimbangkan karena kuat di Python.",
                            "evidence_quotes": [
                                "Backend Developer Python di PT X"
                            ],
                        }
                    )
                },
            },
        )
    )

    payload = {
        "task": "skill_match",
        "context": "Backend Engineer min 3 tahun",
        "requirements": ["Python", "Docker"],
        "threshold": 0.6,
        "explain": True,
        "lang": "id",
        "extract_fields": True,
        "text": (
            "Nama: Budi\nPengalaman: Backend Developer Python di PT X (2022-2025).\n"
            "Skills: Python, FastAPI."
        ),
    }
    resp = client.post("/api/v1/recommend", json=payload)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert clairic_route.called
    assert clef_route.called
    assert llm_route.called
    assert body["recommendation"]["decision"] == "consider"
    assert "Python" in body["recommendation"]["matched_skills"]
    assert "Docker" in body["recommendation"]["missing_skills"]
    assert body["explanation"]["summary"]
    assert body["ocr"]["method"] == "clairic"


@respx.mock
def test_ocr_endpoint_image(client, sample_png_bytes):
    clairic = respx.post(f"{BASE}/run/@cf/cloudflare/clairic").mock(
        return_value=Response(
            200,
            json={
                "success": True,
                "result": {"answers": _clairic_cv_answers()},
            },
        )
    )

    resp = client.post(
        "/api/v1/ocr",
        files={"file": ("cv.png", sample_png_bytes, "image/png")},
        data={"extract_fields": "true"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert clairic.called
    assert body["ocr"]["method"] == "clairic"
    assert body["ocr"]["fields"]["name"] == "Budi Santoso"
    assert "Budi" in body["ocr"]["full_text"] or "Python" in body["ocr"]["full_text"]


@respx.mock
def test_analyze_endpoint(client, sample_png_bytes):
    # First auto pass + optional typed pass
    respx.post(f"{BASE}/run/@cf/cloudflare/clairic").mock(
        return_value=Response(
            200,
            json={
                "success": True,
                "result": {"answers": _clairic_cv_answers()},
            },
        )
    )
    respx.post(f"{BASE}/run/@cf/cloudflare/clef").mock(
        return_value=Response(
            200,
            json={
                "success": True,
                "result": {
                    "answers": {
                        "document_type": {
                            "value": "cv",
                            "probabilities": {"cv": 0.97, "memo": 0.01, "other": 0.02},
                        },
                        "skill_python": 0.9,
                        "decision": {
                            "value": "strongly_recommend",
                            "probabilities": {
                                "strongly_recommend": 0.8,
                                "consider": 0.15,
                                "not_recommended": 0.05,
                            },
                        },
                        "overall_fit": {"score": 3.2},
                    }
                },
            },
        )
    )
    respx.post(f"{BASE}/run/@cf/zai-org/glm-4.7-flash").mock(
        return_value=Response(
            200,
            json={
                "success": True,
                "result": {
                    "response": json.dumps(
                        {
                            "summary": "Kandidat layak dipertimbangkan untuk Python.",
                            "evidence_quotes": [
                                "Backend Developer Python di PT X"
                            ],
                        }
                    )
                },
            },
        )
    )

    request = {
        "task": "auto",
        "context": "Backend Engineer",
        "requirements": ["Python"],
        "explain": True,
        "lang": "id",
    }
    resp = client.post(
        "/api/v1/analyze",
        files={"file": ("cv.png", sample_png_bytes, "image/png")},
        data={"request": json.dumps(request)},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ocr"]["method"] == "clairic"
    assert body["ocr"]["full_text"]
    assert body["recommendation"]["decision"] == "strongly_recommend"
    assert body["explanation"]["summary"]
