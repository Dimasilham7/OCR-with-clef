"""Batch Clairic+Clef analyze on sample CVs → Excel report."""
from __future__ import annotations

import asyncio
import json
import traceback
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from app.api.deps import get_explain_service, get_ocr_service, get_recommend_service
from app.schemas import AnalyzeRequest, TaskType

CV_DIR = Path(r"D:\Kerja\itgroup\fixed project\ai_forecasting\data")
OUT_XLSX = Path(r"D:\portofolio\OCR-with-llm\results\cv_clairic_clef_results.xlsx")
OUT_JSON = Path(r"D:\portofolio\OCR-with-llm\results\cv_clairic_clef_results.json")

REQUIREMENTS = [
    "Python",
    "Machine Learning",
    "Deep Learning",
    "SQL",
    "Data Analysis",
    "Tableau",
]
CONTEXT = "Junior Machine Learning / Data Analyst"
THRESHOLD = 0.6


async def analyze_one(path: Path) -> dict:
    content = path.read_bytes()
    request = AnalyzeRequest(
        task=TaskType.skill_match,
        context=CONTEXT,
        requirements=REQUIREMENTS,
        threshold=THRESHOLD,
        explain=True,
        lang="id",
        extract_fields=True,
    )

    ocr_service = get_ocr_service()
    recommend_service = get_recommend_service()
    explain_service = get_explain_service()

    ocr_result, images = await ocr_service.extract(
        filename=path.name,
        content=content,
        content_type="application/pdf",
        document_type_hint=None,
        extract_fields=True,
    )

    recommendation, raw_answers, skill_meta, normalized = await recommend_service.recommend(
        request=request,
        ocr_text=ocr_result.full_text,
        fields=ocr_result.fields,
        images=images,
        document_type_hint=(
            ocr_result.document_type.value if ocr_result.document_type else None
        ),
    )

    pages = [(p.page, p.markdown) for p in ocr_result.pages]
    explanation = await explain_service.explain(
        recommendation=recommendation,
        answers=normalized,
        skill_meta=skill_meta,
        ocr_text=ocr_result.full_text,
        pages=pages,
        lang=request.lang,
        use_llm=request.explain,
        context=request.context,
    )

    fields = ocr_result.fields or {}
    name = fields.get("candidate_name") or fields.get("full_name") or fields.get("name")
    if isinstance(name, dict):
        name = name.get("value") or name.get("text")

    skill_rows = []
    for req in REQUIREMENTS:
        key = f"has_{req.lower().replace(' ', '_')}"
        # try several key styles from raw_answers
        ans = None
        for k, v in (raw_answers or {}).items():
            kl = str(k).lower()
            if req.lower().replace(" ", "_") in kl or req.lower() in kl:
                ans = v
                break
        matched = req in (recommendation.matched_skills or [])
        skill_rows.append(
            {
                "requirement": req,
                "matched": matched,
                "raw": ans,
            }
        )

    return {
        "filename": path.name,
        "candidate_name": name,
        "document_type": (
            ocr_result.document_type.value if ocr_result.document_type else None
        ),
        "ocr_method": ocr_result.method,
        "ocr_chars": len(ocr_result.full_text or ""),
        "ocr_preview": (ocr_result.full_text or "")[:800],
        "full_text": ocr_result.full_text or "",
        "fields": fields,
        "warnings": list(ocr_result.warnings or []),
        "decision": recommendation.decision,
        "fit_score": recommendation.fit_score,
        "decision_probabilities": recommendation.decision_probabilities,
        "matched_skills": recommendation.matched_skills,
        "missing_skills": recommendation.missing_skills,
        "skill_rows": skill_rows,
        "details": recommendation.details,
        "explanation_summary": explanation.summary if explanation else None,
        "strengths": explanation.strengths if explanation else [],
        "gaps": explanation.gaps if explanation else [],
        "risks": explanation.risks if explanation else [],
        "raw_answers": raw_answers,
        "error": None,
    }


def write_xlsx(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()

    header_font = Font(name="Arial", bold=True, color="FFFFFF", size=11)
    body_font = Font(name="Arial", size=10)
    header_fill = PatternFill("solid", fgColor="1F4E79")
    wrap = Alignment(wrap_text=True, vertical="top")
    thin = Border(
        left=Side(style="thin", color="D9D9D9"),
        right=Side(style="thin", color="D9D9D9"),
        top=Side(style="thin", color="D9D9D9"),
        bottom=Side(style="thin", color="D9D9D9"),
    )

    # --- Summary ---
    ws = wb.active
    ws.title = "Summary"
    summary_headers = [
        "Filename",
        "Candidate",
        "Decision",
        "Fit Score",
        "Matched Skills",
        "Missing Skills",
        "OCR Method",
        "OCR Chars",
        "Doc Type",
        "Explanation",
        "Strengths",
        "Gaps",
        "Warnings / Error",
        "Job Context",
    ]
    ws.append(summary_headers)
    for col, _ in enumerate(summary_headers, 1):
        cell = ws.cell(1, col)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(vertical="center")

    for r in rows:
        probs = r.get("decision_probabilities") or {}
        prob_txt = ", ".join(f"{k}:{v:.2f}" for k, v in probs.items()) if probs else ""
        decision = r.get("decision") or ""
        if prob_txt:
            decision = f"{decision} ({prob_txt})" if decision else prob_txt
        err = r.get("error")
        warn = "; ".join(r.get("warnings") or [])
        if err:
            warn = f"ERROR: {err}" + (f" | {warn}" if warn else "")

        ws.append(
            [
                r.get("filename"),
                r.get("candidate_name") or "",
                decision,
                r.get("fit_score"),
                ", ".join(r.get("matched_skills") or []),
                ", ".join(r.get("missing_skills") or []),
                r.get("ocr_method"),
                r.get("ocr_chars"),
                r.get("document_type") or "",
                r.get("explanation_summary") or "",
                "; ".join(r.get("strengths") or []),
                "; ".join(r.get("gaps") or []),
                warn,
                CONTEXT,
            ]
        )

    widths = [28, 18, 28, 12, 36, 36, 14, 10, 12, 48, 36, 36, 36, 40]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, max_col=len(summary_headers)):
        for cell in row:
            cell.font = body_font
            cell.alignment = wrap
            cell.border = thin
    ws.auto_filter.ref = f"A1:{get_column_letter(len(summary_headers))}{ws.max_row}"
    ws.freeze_panes = "A2"

    # --- Skill Match ---
    ws2 = wb.create_sheet("Skill Match")
    skill_headers = ["Filename", "Candidate", "Requirement", "Matched", "Raw Answer"]
    ws2.append(skill_headers)
    for col, _ in enumerate(skill_headers, 1):
        cell = ws2.cell(1, col)
        cell.font = header_font
        cell.fill = header_fill
    for r in rows:
        for s in r.get("skill_rows") or []:
            raw = s.get("raw")
            if isinstance(raw, (dict, list)):
                raw = json.dumps(raw, ensure_ascii=False)
            ws2.append(
                [
                    r.get("filename"),
                    r.get("candidate_name") or "",
                    s.get("requirement"),
                    "YES" if s.get("matched") else "NO",
                    str(raw) if raw is not None else "",
                ]
            )
    for i, w in enumerate([28, 18, 20, 10, 60], 1):
        ws2.column_dimensions[get_column_letter(i)].width = w
    for row in ws2.iter_rows(min_row=2, max_row=max(2, ws2.max_row), max_col=5):
        for cell in row:
            cell.font = body_font
            cell.alignment = wrap
            cell.border = thin
    ws2.freeze_panes = "A2"

    # --- OCR Extract ---
    ws3 = wb.create_sheet("OCR Extract")
    ocr_headers = ["Filename", "Candidate", "OCR Preview", "Full Text"]
    ws3.append(ocr_headers)
    for col, _ in enumerate(ocr_headers, 1):
        cell = ws3.cell(1, col)
        cell.font = header_font
        cell.fill = header_fill
    for r in rows:
        ws3.append(
            [
                r.get("filename"),
                r.get("candidate_name") or "",
                r.get("ocr_preview") or "",
                r.get("full_text") or "",
            ]
        )
    for i, w in enumerate([28, 18, 50, 80], 1):
        ws3.column_dimensions[get_column_letter(i)].width = w
    for row in ws3.iter_rows(min_row=2, max_row=max(2, ws3.max_row), max_col=4):
        for cell in row:
            cell.font = body_font
            cell.alignment = wrap
            cell.border = thin
    ws3.freeze_panes = "A2"

    # --- Notes ---
    ws4 = wb.create_sheet("Notes")
    ws4["A1"] = "Assumptions / Notes"
    ws4["A1"].font = Font(name="Arial", bold=True, size=12)
    notes = [
        f"Job context: {CONTEXT}",
        f"Requirements: {', '.join(REQUIREMENTS)}",
        f"Threshold: {THRESHOLD}",
        "Pipeline: Clairic (extract) → Clef (skill_match decide) → optional explanation",
        f"Source CV folder: {CV_DIR}",
        "Credentials loaded from project .env (CLOUDFLARE_ACCOUNT_ID / CLOUDFLARE_API_TOKEN)",
    ]
    for i, n in enumerate(notes, 3):
        ws4[f"A{i}"] = n
        ws4[f"A{i}"].font = body_font
        ws4[f"A{i}"].alignment = wrap
    ws4.column_dimensions["A"].width = 100

    wb.save(path)


async def main() -> None:
    pdfs = sorted(CV_DIR.glob("*.pdf"))
    if not pdfs:
        raise SystemExit(f"No PDFs in {CV_DIR}")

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
            print(f"  FAILED: {exc}", flush=True)
            traceback.print_exc()
            row = {
                "filename": pdf.name,
                "candidate_name": None,
                "document_type": None,
                "ocr_method": None,
                "ocr_chars": 0,
                "ocr_preview": "",
                "full_text": "",
                "fields": {},
                "warnings": [],
                "decision": None,
                "fit_score": None,
                "decision_probabilities": None,
                "matched_skills": [],
                "missing_skills": [],
                "skill_rows": [{"requirement": r, "matched": False, "raw": None} for r in REQUIREMENTS],
                "details": {},
                "explanation_summary": None,
                "strengths": [],
                "gaps": [],
                "risks": [],
                "raw_answers": {},
                "error": str(exc),
            }
        rows.append(row)

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    # Drop huge nested fields for json companion if needed — keep full for debugging
    OUT_JSON.write_text(json.dumps(rows, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    write_xlsx(rows, OUT_XLSX)
    print(f"Wrote {OUT_XLSX}", flush=True)
    print(f"Wrote {OUT_JSON}", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
