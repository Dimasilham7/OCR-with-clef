from app.services.clairic_schemas import (
    build_readable_text,
    fields_for_document_type,
    guess_document_type_from_hint_and_answers,
    normalize_clairic_answers,
)


def test_fields_for_cv_include_skills():
    fields = fields_for_document_type("cv")
    assert fields["skills"]["type"] == "list"
    assert fields["body_text"]["type"] == "text"
    assert fields["years_experience"]["type"] == "estimate"


def test_normalize_clairic_answers():
    raw = {
        "name": {
            "type": "text",
            "value": "Budi Santoso",
            "confidence": 0.99,
            "p_null": 0.0,
            "span": [0, 12],
        },
        "skills": {"type": "list", "value": ["Python", "FastAPI"], "confidence": 0.95},
        "missing": {"type": "text", "value": None, "p_null": 0.99, "confidence": 0.9},
        "years_experience": {
            "type": "estimate",
            "value": 3,
            "median": 3,
            "p10": 2,
            "p90": 4,
        },
    }
    out = normalize_clairic_answers(raw)
    assert out["values"]["name"] == "Budi Santoso"
    assert out["values"]["skills"] == ["Python", "FastAPI"]
    assert out["values"]["missing"] is None
    assert out["values"]["years_experience"] == 3
    assert out["meta"]["name"]["confidence"] == 0.99


def test_build_readable_text():
    text = build_readable_text(
        {
            "document_kind": "Curriculum Vitae",
            "name": "Budi Santoso",
            "skills": ["Python", "Docker"],
            "body_text": "Backend developer with FastAPI experience.",
        }
    )
    assert "Budi Santoso" in text
    assert "Python" in text
    assert "Backend developer" in text


def test_guess_type_from_kind():
    answers = {
        "document_kind": {"value": "Internal Memo"},
        "subject": {"value": "Policy update"},
        "from": {"value": "HR"},
        "to": {"value": "All staff"},
    }
    assert guess_document_type_from_hint_and_answers(None, answers) == "memo"
