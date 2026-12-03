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
    service = RecommendationService()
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


def test_aggregate_position_recommend_roles():
    raw = {
        "role_data_analyst": 0.4,
        "role_sales_executive": 0.85,
        "role_qa_engineer": 0.6,
        "best_role": {"value": "qa_engineer", "probabilities": {"qa_engineer": 0.5, "data_analyst": 0.3}},
    }
    result = RecommendationService().aggregate(
        request=AnalyzeRequest(task=TaskType.position_recommend),
        answers=normalize_answers(raw),
        skill_meta={
            "role_data_analyst": "Data Analyst",
            "role_sales_executive": "Sales Executive",
            "role_qa_engineer": "QA Engineer",
        },
    )
    assert result.best_role == "QA Engineer"
    assert result.role_scores["Sales Executive"] == 0.85
    assert [r.role for r in result.recommended_roles] == ["Sales Executive", "QA Engineer", "Data Analyst"]
    assert [r.rank for r in result.recommended_roles] == [1, 2, 3]
    assert result.matched_skills == [] and result.missing_skills == []


def test_aggregate_best_role_falls_back_to_top_score():
    result = RecommendationService().aggregate(
        request=AnalyzeRequest(task=TaskType.position_recommend),
        answers=normalize_answers({"role_a": 0.2, "role_b": 0.9}),
        skill_meta={"role_a": "A", "role_b": "B"},
    )
    assert result.best_role == "B"
