"""MCP server exposing OCR / analyze / general tools for Claude Code (provider: gemini or claude).

Token notes: tool results land in the calling Claude's context, so results are compact by
default (no full document text, no raw per-question answers). Pass verbose=True for all of it.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

_REPO = Path(__file__).resolve().parents[1]


def _venv_python() -> Path | None:
    for rel in (".venv/Scripts/python.exe", ".venv/bin/python", "venv/Scripts/python.exe", "venv/bin/python"):
        cand = _REPO / rel
        if cand.is_file():
            return cand
    return None


try:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP as _Server
except ImportError:
    try:  # mcp 2.x renamed FastMCP -> MCPServer (same tool()/run() API)
        from mcp.server.mcpserver import MCPServer as _Server
    except ImportError:
        # Launched with an interpreter that lacks the deps (e.g. bare `python` in .mcp.json):
        # re-run this server with the repo's virtualenv, sharing our stdio.
        venv = _venv_python()
        if __name__ == "__main__" and venv and Path(sys.executable).resolve() != venv.resolve():
            env = {**os.environ, "PYTHONPATH": str(_REPO)}
            sys.exit(subprocess.call([str(venv), "-m", "mcp_server.server"], cwd=str(_REPO), env=env))
        raise

if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

from app.api.deps import get_cv_quota, get_pipeline, resolve_provider  # noqa: E402
from app.schemas import AnalyzeRequest, AnalyzeResponse, GeneralRequest, TaskType  # noqa: E402

mcp = _Server("ocr-clef")


# provider "" = DEFAULT_PROVIDER from .env (resolve_provider handles it)


def _read_file(path: str) -> tuple[str, bytes]:
    p = Path(path).expanduser().resolve()
    if not p.exists() or not p.is_file():
        raise FileNotFoundError(f"File not found: {p}")
    return p.name, p.read_bytes()


def compact_analysis(result: AnalyzeResponse) -> dict[str, Any]:
    """What a caller needs to act on — skips the CV text and per-question raw answers."""
    rec = result.recommendation
    out: dict[str, Any] = {}
    if rec is not None:
        cal = (rec.details or {}).get("calibration") or {}
        out["recommendation"] = {
            "decision": rec.decision,
            "fit_score": rec.fit_score,
            "best_role": rec.best_role,
            "recommended_roles": [r.model_dump() for r in rec.recommended_roles[:5]],
            "matched_skills": rec.matched_skills,
            "missing_skills": rec.missing_skills,
            "provider": (rec.details or {}).get("provider"),
            "agreement": cal.get("agreement"),
            "llm_calls": (rec.details or {}).get("llm_calls"),
        }
    if result.explanation is not None:
        out["explanation"] = result.explanation.model_dump(exclude_defaults=True)
    if result.ocr is not None:
        out["document"] = {
            "method": result.ocr.method,
            "type": result.ocr.document_type.value if result.ocr.document_type else None,
            "chars": len(result.ocr.full_text or ""),
            "warnings": result.ocr.warnings,
        }
    return out


@mcp.tool()
async def ocr_document(
    path: str,
    provider: str = "",
    document_type_hint: str = "auto",
) -> dict[str, Any]:
    """Extract structured fields + readable text from a document file (PDF/image)."""
    filename, content = _read_file(path)
    resolve_provider(provider)
    ocr = await get_pipeline(provider).extract(
        filename=filename,
        content=content,
        document_type_hint=document_type_hint,
    )
    data = ocr.model_dump(exclude_defaults=True)
    # full_text already carries the document; don't send it twice
    for key in ("body_text", "header_text"):
        (data.get("fields") or {}).pop(key, None)
    return data


@mcp.tool()
async def analyze_cv(
    path: str,
    requirements: list[str] | None = None,
    context: str = "",
    target_roles: list[str] | None = None,
    task: str = "auto",
    provider: str = "",
    threshold: float = 0.6,
    explain: bool = True,
    lang: str = "id",
    extract_fields: bool = False,
    verbose: bool = False,
) -> dict[str, Any]:
    """Analyze a CV/PDF (any job family): multi-position recommendation or skill match.

    task: auto | position_recommend | skill_match. With auto, target_roles -> position_recommend,
    requirements/context -> skill_match, otherwise a default role catalog is scored.
    Counts toward the daily CV quota. verbose=True also returns the CV text and raw answers.
    """
    filename, content = _read_file(path)
    roles = target_roles or []
    reqs = requirements or []
    task_norm = (task or "auto").strip().lower()
    if task_norm == "auto":
        if roles:
            task_type = TaskType.position_recommend
        elif reqs or (context or "").strip():
            task_type = TaskType.skill_match
        else:
            task_type = TaskType.auto
    else:
        task_type = TaskType(task_norm)
    req = AnalyzeRequest(
        task=task_type,
        context=context,
        requirements=reqs,
        target_roles=roles,
        threshold=threshold,
        explain=explain,
        lang=lang,
        extract_fields=extract_fields,
        provider=resolve_provider(provider),
    )
    pipeline = get_pipeline(provider)
    with get_cv_quota().slot():
        result = await pipeline.analyze(request=req, filename=filename, content=content)
    return result.model_dump() if verbose else compact_analysis(result)


@mcp.tool()
async def cv_quota() -> dict[str, Any]:
    """Today's CV quota (used / limit / remaining / resets_at)."""
    return get_cv_quota().status()


@mcp.tool()
async def general_suggest(
    purpose: str,
    text: str = "",
    path: str | None = None,
    options: list[str] | None = None,
    checklist: list[str] | None = None,
    output_style: str = "suggestion",
    provider: str = "",
    lang: str = "id",
    instruction: str = "",
    max_tokens: int = 2048,
    verbose: bool = False,
) -> dict[str, Any]:
    """General-purpose suggestion: any purpose, optional file, long-form output."""
    if not (text or "").strip() and not path:
        raise ValueError("Provide text and/or path")

    body = GeneralRequest(
        purpose=purpose,
        text=text or "",
        instruction=instruction,
        options=options or [],
        checklist=checklist or [],
        output_style=output_style,
        lang=lang,
        extract_fields=False,
        max_tokens=max_tokens,
        provider=resolve_provider(provider),
    )
    filename = None
    content = None
    if path:
        filename, content = _read_file(path)
    result = await get_pipeline(provider).general(request=body, filename=filename, content=content)
    if verbose:
        return result.model_dump()
    return result.model_dump(
        include={
            "purpose": True,
            "decision": {"best_option": True, "option_probabilities": True, "checklist_scores": True},
            "suggestion": True,
            "warnings": True,
        },
        exclude_defaults=True,
    )


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
