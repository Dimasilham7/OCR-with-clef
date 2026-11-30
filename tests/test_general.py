from __future__ import annotations

import json

import respx
from httpx import Response

from app.services.general import _parse_suggestion_payload, build_general_clef_questions
from app.schemas import GeneralRequest

ACCOUNT = "test-account"
BASE = f"https://api.cloudflare.com/client/v4/accounts/{ACCOUNT}/ai"


def test_build_general_questions_with_options_and_checklist():
    req = GeneralRequest(
        purpose="Pilih vendor terbaik untuk OCR",
        options=["Vendor A", "Vendor B"],
        checklist=["Ada SLA", "Harga jelas"],
    )
    questions = build_general_clef_questions(req)
    assert "best_option" in questions
    assert questions["best_option"]["type"] == "choice"
    assert "check_ada_sla" in questions or any(k.startswith("check_") for k in questions)
    assert any(k.startswith("score_") for k in questions)


def test_parse_suggestion_json():
    raw = """```json
{
  "title": "Rencana Migrasi",
  "summary": "Mulai dari inventarisasi.",
  "long_text": "## Langkah\\n1. Audit\\n2. Pilot",
  "action_items": ["Audit sistem", "Pilot 2 minggu"],
  "sections": [{"heading": "Risiko", "content": "Downtime"}]
}
```"""
    sug = _parse_suggestion_payload(raw)
    assert sug.title == "Rencana Migrasi"
    assert "Audit" in (sug.long_text or "")
    assert sug.action_items[0] == "Audit sistem"
    assert sug.sections[0]["heading"] == "Risiko"


def test_parse_suggestion_plain_markdown():
    sug = _parse_suggestion_payload("# Judul\n\nIsi panjang di sini.")
    assert sug.title == "Judul"
    assert "Isi panjang" in sug.long_text


@respx.mock
def test_general_text_endpoint(client):
    respx.post(f"{BASE}/run/@cf/cloudflare/clairic").mock(
        return_value=Response(
            200,
            json={
                "success": True,
                "result": {
                    "model": "clairic",
                    "answers": {
                        "document_kind": {
                            "type": "text",
                            "value": "Brief",
                            "confidence": 0.9,
                        },
                        "body_text": {
                            "type": "text",
                            "value": "Butuh OCR untuk invoice dan saran arsitektur.",
                            "confidence": 0.9,
                        },
                        "header_text": {"type": "text", "value": "Brief proyek", "confidence": 0.8},
                        "key_points": {
                            "type": "list",
                            "value": ["OCR invoice", "API suggestion"],
                            "confidence": 0.8,
                        },
                    },
                },
            },
        )
    )
    respx.post(f"{BASE}/run/@cf/cloudflare/clef").mock(
        return_value=Response(
            200,
            json={
                "success": True,
                "result": {
                    "model": "clef",
                    "answers": {
                        "best_option": {
                            "type": "choice",
                            "choice": "cloudflare_workers_ai",
                            "probabilities": {
                                "cloudflare_workers_ai": 0.7,
                                "self_hosted": 0.3,
                            },
                            "confidence": 0.4,
                        },
                        "check_butuh_gpu": {"type": "noul", "noul": 0.2},
                    },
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
                            "title": "Saran Arsitektur OCR",
                            "summary": "Pakai Workers AI dulu, self-host nanti.",
                            "long_text": (
                                "## Rekomendasi\n"
                                "Gunakan Clairic+Clef di Cloudflare untuk MVP, "
                                "lalu evaluasi self-hosted jika volume naik.\n\n"
                                "### Alasan\n"
                                "Time-to-market lebih cepat dan operasional lebih ringan."
                            ),
                            "action_items": [
                                "Setup endpoint /general",
                                "Uji 20 invoice sample",
                                "Bandingkan latency",
                            ],
                            "sections": [
                                {
                                    "heading": "Risiko",
                                    "content": "Kuota Workers AI harian",
                                }
                            ],
                        },
                        ensure_ascii=False,
                    )
                },
            },
        )
    )

    resp = client.post(
        "/api/v1/general/text",
        json={
            "purpose": "Sarankan arsitektur OCR untuk invoice",
            "text": "Butuh OCR untuk invoice dan saran arsitektur. Budget terbatas.",
            "options": ["Cloudflare Workers AI", "Self hosted"],
            "checklist": ["Butuh GPU"],
            "output_style": "suggestion",
            "lang": "id",
            "max_tokens": 1024,
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["purpose"].startswith("Sarankan")
    assert body["suggestion"]["title"] == "Saran Arsitektur OCR"
    assert "Clairic" in body["suggestion"]["long_text"] or "Workers" in body["suggestion"]["long_text"]
    assert len(body["suggestion"]["action_items"]) >= 2
    assert body["decision"] is not None


@respx.mock
def test_general_multipart_with_file(client, sample_png_bytes):
    respx.post(f"{BASE}/run/@cf/cloudflare/clairic").mock(
        return_value=Response(
            200,
            json={
                "success": True,
                "result": {
                    "model": "clairic",
                    "answers": {
                        "document_kind": {
                            "type": "text",
                            "value": "Memo",
                            "confidence": 0.9,
                        },
                        "body_text": {
                            "type": "text",
                            "value": "Mohon buatkan SOP cuti karyawan.",
                            "confidence": 0.9,
                        },
                        "header_text": {"type": "text", "value": "Memo", "confidence": 0.8},
                        "key_points": {
                            "type": "list",
                            "value": ["SOP cuti"],
                            "confidence": 0.8,
                        },
                    },
                },
            },
        )
    )
    respx.post(f"{BASE}/run/@cf/cloudflare/clef").mock(
        return_value=Response(
            200,
            json={
                "success": True,
                "result": {
                    "model": "clef",
                    "answers": {
                        "content_sufficient": {"type": "noul", "noul": 0.8},
                        "overall_fit": {
                            "type": "score",
                            "score": 3.1,
                            "legend": {
                                "0": "Not useful",
                                "1": "Slightly useful",
                                "2": "Moderately useful",
                                "3": "Very useful",
                                "4": "Excellent",
                            },
                            "probabilities": {
                                "0": 0.05,
                                "1": 0.1,
                                "2": 0.2,
                                "3": 0.5,
                                "4": 0.15,
                            },
                        },
                    },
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
                            "title": "Draft SOP Cuti",
                            "summary": "SOP mencakup pengajuan, approval, dan pencatatan.",
                            "long_text": "## SOP Cuti\n1. Ajukan\n2. Approve\n3. Catat di HRIS",
                            "action_items": ["Draft form", "Sosialisasi"],
                            "sections": [],
                        }
                    )
                },
            },
        )
    )

    request = {
        "purpose": "Buatkan draft SOP dari memo ini",
        "output_style": "plan",
        "lang": "id",
    }
    resp = client.post(
        "/api/v1/general",
        files={"file": ("memo.png", sample_png_bytes, "image/png")},
        data={"request": json.dumps(request)},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["suggestion"]["title"] == "Draft SOP Cuti"
    assert "SOP" in body["suggestion"]["long_text"]
