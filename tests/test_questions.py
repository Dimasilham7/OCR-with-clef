from app.schemas import TaskType
from app.services.questions import (
    DEFAULT_ROLE_CATALOG,
    MAX_ROLES_FOR_RECOMMEND,
    QuestionBuilder,
    slugify,
    validate_questions,
)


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


def test_position_recommend_explicit_roles():
    builder = QuestionBuilder()
    questions, meta = builder.build(
        task=TaskType.position_recommend,
        target_roles=["Data Analyst", "Sales Executive"],
    )
    assert "role_data_analyst" in questions
    assert "role_sales_executive" in questions
    assert questions["best_role"]["type"] == "choice"
    assert meta["role_data_analyst"] == "Data Analyst"
    state = builder.build_state(ocr_text="cv", target_roles=["Data Analyst"])
    assert state["target_roles"] == ["Data Analyst"]


def test_position_recommend_default_catalog_capped():
    builder = QuestionBuilder()
    questions, meta = builder.build(task=TaskType.position_recommend)
    assert 1 < len(meta) <= MAX_ROLES_FOR_RECOMMEND
    assert set(meta.values()) <= set(DEFAULT_ROLE_CATALOG)
    assert "best_role" in questions


def test_auto_target_roles_uses_position_recommend():
    questions, meta = QuestionBuilder().build(
        task=TaskType.auto, target_roles=["QA Engineer"], document_type_hint="cv"
    )
    assert "document_type" in questions
    assert meta == {"role_qa_engineer": "QA Engineer"}


def test_auto_context_only_uses_skill_match():
    questions, meta = QuestionBuilder().build(task=TaskType.auto, context="Accountant")
    assert "decision" in questions
    assert meta == {}
    assert "role_accountant" not in questions


def test_auto_bare_cv_uses_catalog():
    questions, meta = QuestionBuilder().build(task=TaskType.auto, document_type_hint="cv")
    assert meta and all(k.startswith("role_") for k in meta)
    assert "best_role" in questions


def test_auto_bare_non_cv_is_generic_hr():
    questions, meta = QuestionBuilder().build(task=TaskType.auto, document_type_hint="memo")
    assert "action_needed" in questions
    assert meta == {}

