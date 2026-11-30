from app.schemas import AnalyzeRequest, TaskType
from app.services.recommend import RecommendationService, normalize_answers


def test_normalize_and_aggregate_skill_match():
    raw = {
        "skill_python": 0.91,
        "skill_docker": {"probability": 0.2},
        "decision": {
            "value": "consider",
            "probabilities": {
                "strongly_recommend": 0.2,
                "consider": 0.7,
                "not_recommended": 0.1,
            },
        },
        "overall_fit": {
            "score": 2.1,
            "probabilities": {"0": 0.05, "1": 0.1, "2": 0.5, "3": 0.3, "4": 0.05},
        },
    }
    answers = normalize_answers(raw)
    service = RecommendationService.__new__(RecommendationService)
    result = service.aggregate(
        request=AnalyzeRequest(
            task=TaskType.skill_match,
            requirements=["Python", "Docker"],
            threshold=0.6,
        ),
        answers=answers,
        skill_meta={"skill_python": "Python", "skill_docker": "Docker"},
    )
    assert result.decision == "consider"
    assert "Python" in result.matched_skills
    assert "Docker" in result.missing_skills
    assert result.fit_score is not None
    assert 0.0 <= result.fit_score <= 1.0
