from app.schemas import TaskType
from app.services.questions import QuestionBuilder, slugify, validate_questions


def test_slugify():
    assert slugify("FastAPI & Docker") == "fastapi_docker"
    assert slugify("???") == "item"


def test_skill_match_includes_evidence_and_decision():
    builder = QuestionBuilder()
    questions, meta = builder.build(
        task=TaskType.skill_match,
        context="Backend Engineer, min 3 years",
        requirements=["Python", "Docker"],
    )
    assert "skill_python" in questions
    assert "skill_docker" in questions
    assert questions["decision"]["type"] == "choice"
    assert "ev_python_experience" in questions
    assert meta["skill_python"] == "Python"
    assert len(questions) <= 64


def test_validate_questions_rejects_empty():
    try:
        validate_questions({})
        assert False, "expected ValueError"
    except ValueError:
        pass


def test_question_budget_drops_evidence_first():
    builder = QuestionBuilder()
    many = [f"Skill{i}" for i in range(30)]
    questions, _meta = builder.build(
        task=TaskType.skill_match,
        context="Role",
        requirements=many,
        include_evidence=True,
    )
    assert len(questions) <= 64
    assert "decision" in questions
    assert "overall_fit" in questions


def test_memo_triage_template():
    builder = QuestionBuilder()
    questions, meta = builder.build(task=TaskType.memo_triage, context="HR memo")
    assert questions["urgent"]["type"] == "noul"
    assert questions["department"]["type"] == "choice"
    assert meta == {}
