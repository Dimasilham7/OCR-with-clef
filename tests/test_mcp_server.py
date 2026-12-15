from __future__ import annotations

from app.schemas import AnalyzeResponse, OcrResult, RecommendationResult


def test_compact_analysis_drops_cv_text_and_raw_answers():
    from mcp_server.server import compact_analysis

    result = AnalyzeResponse(
        ocr=OcrResult(method="local_text", full_text="VERY LONG CV TEXT " * 500),
        recommendation=RecommendationResult(decision="consider", matched_skills=["Python"],
                                            details={"calibration": {"agreement": 1.0}, "provider": "claude"}),
        raw_answers={"skill_python": {"noul": 0.9}},
    )
    out = compact_analysis(result)
    assert "VERY LONG CV TEXT" not in str(out)
    assert "raw_answers" not in out
    assert out["recommendation"]["decision"] == "consider"
    assert out["document"]["chars"] > 1000
