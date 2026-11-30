"""Batch Gemini-CLI analyze on sample CVs → Excel (+ optional compare to Clairic sheet)."""
from __future__ import annotations

import asyncio
import json
import traceback
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from app.api.deps import get_gemini_client, get_gemini_pipeline, reset_singletons
from app.schemas import AnalyzeRequest, Provider, TaskType

CV_DIR = Path(r"D:\Kerja\itgroup\fixed project\ai_forecasting\data")
OUT_XLSX = Path(r"D:\portofolio\OCR-with-llm\results\cv_gemini_results.xlsx")
OUT_JSON = Path(r"D:\portofolio\OCR-with-llm\results\cv_gemini_results.json")
COMPARE_XLSX = Path(r"D:\portofolio\OCR-with-llm\results\cv_gemini_vs_clef.xlsx")
CLEF_JSON = Path(r"D:\portofolio\OCR-with-llm\results\cv_clairic_clef_results.json")

REQUIREMENTS = [
    "Python",
    "Machine Learning",
    "Deep Learning",
    "SQL",
    "Data Analysis",
    "Tableau",
]
CONTEXT = "Junior Machine Learning / Data Analyst"


async def analyze_one(path: Path) -> dict:
    pipeline = get_gemini_pipeline()
    request = AnalyzeRequest(
        task=TaskType.skill_match,
        context=CONTEXT,
        requirements=REQUIREMENTS,
        threshold=0.6,
        explain=True,
        lang="id",
        provider=Provider.gemini,
    )
    result = await pipeline.analyze(
        request=request,
        filename=path.name,
        content=path.read_bytes(),
    )
    rec = result.recommendation
    ocr = result.ocr
    fields = (ocr.fields if ocr else None) or {}
    return {
        "filename": path.name,
        "candidate_name": fields.get("name"),
        "decision": rec.decision if rec else None,
        "fit_score": rec.fit_score if rec else None,
        "decision_probabilities": rec.decision_probabilities if rec else None,
        "matched_skills": rec.matched_skills if rec else [],
        "missing_skills": rec.missing_skills if rec else [],
        "ocr_method": ocr.method if ocr else None,
        "ocr_chars": len(ocr.full_text or "") if ocr else 0,
        "explanation": result.explanation.summary if result.explanation else None,
        "calibration": (result.raw_answers or {}).get("_calibration"),
        "raw_answers": result.raw_answers,
        "error": None,
    }


def write_xlsx(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "Gemini Summary"
    headers = [
        "Filename",
        "Candidate",
        "Decision",
        "Fit Score",
        "Matched",
        "Missing",
        "OCR Chars",
        "Calibration Agreement",
        "Explanation",
    ]
    ws.append(headers)
    for c, _ in enumerate(headers, 1):
        cell = ws.cell(1, c)
        cell.font = Font(name="Arial", bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="0F9D58")
    for r in rows:
        cal = r.get("calibration") or {}
        ws.append(
            [
                r.get("filename"),
                r.get("candidate_name") or "",
                r.get("decision"),
                r.get("fit_score"),
                ", ".join(r.get("matched_skills") or []),
                ", ".join(r.get("missing_skills") or []),
                r.get("ocr_chars"),
                cal.get("agreement"),
                (r.get("explanation") or "")[:500],
            ]
        )
    for i, w in enumerate([28, 18, 16, 12, 36, 36, 10, 14, 50], 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    for row in ws.iter_rows(min_row=2, max_row=max(2, ws.max_row), max_col=len(headers)):
        for cell in row:
            cell.font = Font(name="Arial", size=10)
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    wb.save(path)


def write_compare(gemini_rows: list[dict], path: Path) -> None:
    if not CLEF_JSON.exists():
        return
    clef = {
        r["filename"]: r
        for r in json.loads(CLEF_JSON.read_text(encoding="utf-8"))
    }
    wb = Workbook()
    ws = wb.active
    ws.title = "Compare"
    headers = [
        "Filename",
        "Clef Decision",
        "Gemini Decision",
        "Clef Fit",
        "Gemini Fit",
        "Clef Matched",
        "Gemini Matched",
    ]
    ws.append(headers)
    for c, _ in enumerate(headers, 1):
        cell = ws.cell(1, c)
        cell.font = Font(name="Arial", bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E79")
    for g in gemini_rows:
        c = clef.get(g["filename"]) or {}
        ws.append(
            [
                g.get("filename"),
                c.get("decision"),
                g.get("decision"),
                c.get("fit_score"),
                g.get("fit_score"),
                ", ".join(c.get("matched_skills") or []),
                ", ".join(g.get("matched_skills") or []),
            ]
        )
    for i, w in enumerate([28, 16, 16, 12, 12, 36, 36], 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


async def main() -> None:
    reset_singletons()
    client = get_gemini_client()
    if not client.binary_available():
        raise SystemExit(
            "Gemini CLI not found. Install: npm install -g @google/gemini-cli"
        )
    if not client.available():
        raise SystemExit(
            "Gemini CLI not logged in. Run `gemini` once and choose Login with Google "
            "(akun itgroupinc.asia)."
        )

    pdfs = sorted(CV_DIR.glob("*.pdf"))
    rows: list[dict] = []
    for pdf in pdfs:
        print(f"Analyzing {pdf.name} ...", flush=True)
        try:
            row = await analyze_one(pdf)
            print(
                f"  decision={row.get('decision')} fit={row.get('fit_score')} "
                f"chars={row.get('ocr_chars')}",
                flush=True,
            )
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            row = {
                "filename": pdf.name,
                "candidate_name": None,
                "decision": None,
                "fit_score": None,
                "decision_probabilities": None,
                "matched_skills": [],
                "missing_skills": [],
                "ocr_method": "gemini_cli",
                "ocr_chars": 0,
                "explanation": None,
                "calibration": None,
                "raw_answers": {},
                "error": str(exc),
            }
        rows.append(row)

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(
        json.dumps(rows, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    write_xlsx(rows, OUT_XLSX)
    write_compare(rows, COMPARE_XLSX)
    print(f"Wrote {OUT_XLSX}", flush=True)
    if COMPARE_XLSX.exists():
        print(f"Wrote {COMPARE_XLSX}", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
