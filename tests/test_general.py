from __future__ import annotations

import json

from app.services.general import _parse_suggestion_payload, build_general_clef_questions
from app.schemas import GeneralRequest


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


def test_general_text_endpoint(client, fake_gemini):
    resp = client.post(
        "/api/v1/general/text",
        json={
            "purpose": "Sarankan arsitektur OCR untuk invoice",
            "text": "Butuh OCR untuk invoice dan saran arsitektur. Budget terbatas.",
            "options": ["Managed API", "Self hosted"],
            "checklist": ["Butuh GPU"],
            "output_style": "suggestion",
            "lang": "id",
            "max_tokens": 1024,
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["purpose"].startswith("Sarankan")
    assert body["suggestion"]["title"] == "Saran"
    assert len(body["suggestion"]["action_items"]) >= 2
    assert body["decision"] is not None


def test_general_text_requires_text(client):
    resp = client.post("/api/v1/general/text", json={"purpose": "Tes tanpa teks"})
    assert resp.status_code == 400


def test_general_multipart_with_file(client, fake_gemini, sample_png_bytes):
    request = {"purpose": "Buatkan draft SOP dari memo ini", "output_style": "plan", "lang": "id"}
    resp = client.post(
        "/api/v1/general",
        files={"file": ("memo.png", sample_png_bytes, "image/png")},
        data={"request": json.dumps(request)},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["suggestion"]["long_text"]
