from app.schemas import RecommendationResult
from app.services.explain import build_rule_based_reasons, verify_quotes


def test_rule_based_reasons_skill_match():
    recommendation = RecommendationResult(
        decision="consider",
        matched_skills=["Python"],
        missing_skills=["Docker"],
    )
    answers = {
        "skill_python": {"type": "noul", "probability": 0.94},
        "ev_python_experience": {"type": "noul", "probability": 0.9},
        "ev_python_cert": {"type": "noul", "probability": 0.8},
        "skill_docker": {"type": "noul", "probability": 0.12},
        "meets_min_experience": {"type": "noul", "probability": 0.3},
    }
    meta = {"skill_python": "Python", "skill_docker": "Docker"}
    result = build_rule_based_reasons(
        recommendation=recommendation,
        answers=answers,
        skill_meta=meta,
        lang="id",
    )
    assert any("Python" in s for s in result.strengths)
    assert any("Docker" in g for g in result.gaps)
    assert any("pengalaman" in r.lower() for r in result.risks)


def test_verify_quotes_keeps_only_real_quotes():
    text = "Backend Developer di PT Nusantara Technology (2023-2025). Menguasai Python dan FastAPI."
    quotes = [
        "Backend Developer di PT Nusantara Technology (2023-2025)",
        "ahli quantum computing alien",
        "FastAPI",
    ]
    verified = verify_quotes(quotes, text, pages=[(1, text)])
    assert len(verified) == 1
    assert "Nusantara" in verified[0].quote
    assert verified[0].page == 1
