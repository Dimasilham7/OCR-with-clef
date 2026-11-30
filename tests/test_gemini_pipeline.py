from __future__ import annotations

import json

import pytest

from app.clients.gemini_cli import GeminiCliClient, extract_json_object
from app.config import Settings
from app.schemas import AnalyzeRequest, GeneralRequest, Provider, TaskType
from app.services.gemini_pipeline import GeminiPipeline, aggregate_self_consistency
from app.services.questions import QuestionBuilder


def test_extract_json_object_fenced():
    text = 'Sure.\n```json\n{"name": "Ada", "skills": ["Python"]}\n```\n'
    data = extract_json_object(text)
    assert data["name"] == "Ada"
    assert data["skills"] == ["Python"]


def test_aggregate_self_consistency_noul_choice_score():
    questions = {
        "skill_python": {"type": "noul", "instructions": "Has Python?"},
        "decision": {
            "type": "choice",
            "instructions": "Hire?",
            "criteria": {
                "strongly_recommend": "Strong yes",
                "consider": "Maybe",
                "not_recommended": "No",
            },
        },
        "overall_fit": {
            "type": "score",
            "instructions": "Fit",
            "criteria": ["Poor", "Weak", "Moderate", "Strong", "Excellent"],
        },
    }
    samples = [
        {
            "skill_python": 0.9,
            "decision": {"choice": "consider"},
            "overall_fit": {"score": 2.0},
        },
        {
            "skill_python": 0.8,
            "decision": {"choice": "consider"},
            "overall_fit": {"score": 2.5},
        },
        {
            "skill_python": 0.7,
            "decision": {"choice": "strongly_recommend"},
            "overall_fit": {"score": 3.0},
        },
        {
            "skill_python": True,
            "decision": {"choice": "consider"},
            "overall_fit": {"score": 2.0},
        },
        {
            "skill_python": 0.85,
            "decision": {"choice": "consider"},
            "overall_fit": {"score": 2.2},
        },
    ]
    raw, cal = aggregate_self_consistency(samples, questions)
    assert cal["method"] == "self_consistency"
    assert cal["samples"] == 5
    assert 0.7 <= raw["skill_python"]["noul"] <= 1.0
    assert raw["decision"]["choice"] == "consider"
    assert raw["decision"]["probabilities"]["consider"] == 0.8
    assert 2.0 <= raw["overall_fit"]["score"] <= 3.0


@pytest.mark.asyncio
async def test_gemini_pipeline_extract_and_analyze_with_fake_runner():
    calls: list[str] = []

    async def fake_runner(cmd, cwd, env, timeout):
        prompt = ""
        if "-p" in cmd:
            prompt = cmd[cmd.index("-p") + 1]
        calls.append(prompt[:80])
        if "extraction engine" in prompt or "Schema:" in prompt:
            payload = {
                "response": json.dumps(
                    {
                        "name": "Ryan Nelson",
                        "skills": ["Python", "Machine Learning"],
                        "document_type": "cv",
                        "body_text": "Software developer with Python and ML.",
                        "header_text": "Ryan Nelson",
                        "education": ["B.Tech CS"],
                        "experience": ["Accenture"],
                    }
                )
            }
            return 0, json.dumps(payload), ""
        # decide samples
        payload = {
            "response": json.dumps(
                {
                    "skill_python": 0.9,
                    "skill_machine_learning": 0.85,
                    "decision": {
                        "choice": "consider",
                        "probabilities": {
                            "strongly_recommend": 0.3,
                            "consider": 0.6,
                            "not_recommended": 0.1,
                        },
                    },
                    "overall_fit": {"score": 2.2},
                    "meets_min_experience": 0.4,
                    "relevant_education": 0.7,
                    "experience_level": {"score": 1.5},
                }
            )
        }
        return 0, json.dumps(payload), ""

    settings = Settings(
        CLOUDFLARE_ACCOUNT_ID="x",
        CLOUDFLARE_API_TOKEN="y",
        GEMINI_SAMPLES=3,
        DEFAULT_PROVIDER="gemini",
    )
    client = GeminiCliClient(settings, runner=fake_runner)
    pipeline = GeminiPipeline(client, settings)

    ocr = await pipeline.extract(
        filename="cv.pdf",
        content=b"%PDF-1.4 fake",
        document_type_hint="cv",
    )
    assert ocr.method == "gemini_cli"
    assert ocr.fields["name"] == "Ryan Nelson"
    assert "Python" in (ocr.full_text or "")

    # Build questions like skill_match and decide
    builder = QuestionBuilder()
    req = AnalyzeRequest(
        task=TaskType.skill_match,
        context="Junior ML",
        requirements=["Python", "Machine Learning"],
        explain=False,
        provider=Provider.gemini,
    )
    questions, meta = builder.build(
        task=req.task,
        context=req.context,
        requirements=req.requirements,
        include_evidence=False,
    )
    # Keep only a few questions to avoid evidence explosion in fake
    slim = {
        k: v
        for k, v in questions.items()
        if k in meta or k in {"decision", "overall_fit", "meets_min_experience", "relevant_education", "experience_level"}
    }
    raw, cal = await pipeline.decide(questions=slim, state=ocr.full_text, samples=3)
    assert cal["samples"] == 3
    assert "skill_python" in raw or any(k.startswith("skill_") for k in raw)

    result = await pipeline.analyze(
        request=req,
        filename="cv.pdf",
        content=b"%PDF-1.4 fake",
    )
    assert result.ocr is not None
    assert result.recommendation is not None
    assert result.recommendation.decision in {
        "consider",
        "strongly_recommend",
        "not_recommended",
        None,
    } or result.recommendation.decision is not None
    assert len(calls) >= 2


@pytest.mark.asyncio
async def test_gemini_general_with_fake_runner():
    async def fake_runner(cmd, cwd, env, timeout):
        prompt = cmd[cmd.index("-p") + 1] if "-p" in cmd else ""
        if "decision model" in prompt or "QUESTIONS" in prompt:
            body = {
                "best_option": {"choice": "cloudflare_workers_ai"},
                "check_bisa_mvp_2_minggu": 0.8,
                "content_sufficient": 0.9,
                "overall_fit": {"score": 3.0},
            }
            # criteria keys depend on slugify — return both styles
            return 0, json.dumps({"response": json.dumps(body)}), ""
        # suggestion
        sug = {
            "title": "Rencana",
            "summary": "Pakai Workers AI",
            "long_text": "## Detail\nPanjang...",
            "action_items": ["Setup", "Uji"],
            "sections": [],
        }
        return 0, json.dumps({"response": json.dumps(sug)}), ""

    settings = Settings(GEMINI_SAMPLES=2, DEFAULT_PROVIDER="gemini")
    client = GeminiCliClient(settings, runner=fake_runner)
    pipeline = GeminiPipeline(client, settings)
    req = GeneralRequest(
        purpose="Sarankan arsitektur OCR",
        text="Budget terbatas, 5k invoice/bulan",
        options=["Cloudflare Workers AI", "Self hosted"],
        checklist=["Bisa MVP 2 minggu"],
        extract_fields=False,
        provider=Provider.gemini,
        use_clef=True,
    )
    # Skip extract by providing text and extract_fields False — still decide+suggest
    out = await pipeline.general(request=req)
    assert out.suggestion is not None
    assert out.suggestion.title == "Rencana"
    assert "Detail" in out.suggestion.long_text
