"""MCP server exposing OCR / analyze / general tools for Claude Code (provider: gemini or claude)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

from app.api.deps import get_pipeline, resolve_provider
from app.schemas import AnalyzeRequest, GeneralRequest, TaskType

mcp = FastMCP("ocr-clef")


def _read_file(path: str) -> tuple[str, bytes]:
    p = Path(path).expanduser().resolve()
    if not p.exists() or not p.is_file():
        raise FileNotFoundError(f"File not found: {p}")
    return p.name, p.read_bytes()


@mcp.tool()
async def ocr_document(
    path: str,
    provider: str = "gemini",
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
    return ocr.model_dump()


@mcp.tool()
async def analyze_cv(
    path: str,
    requirements: list[str] | None = None,
    context: str = "Junior Machine Learning / Data Analyst",
    provider: str = "gemini",
    threshold: float = 0.6,
    explain: bool = True,
    lang: str = "id",
) -> dict[str, Any]:
    """Analyze a CV/PDF for skill match and hiring recommendation."""
    filename, content = _read_file(path)
    req = AnalyzeRequest(
        task=TaskType.skill_match,
        context=context,
        requirements=requirements or ["Python", "Machine Learning"],
        threshold=threshold,
        explain=explain,
        lang=lang,
        provider=resolve_provider(provider),
    )
    result = await get_pipeline(provider).analyze(request=req, filename=filename, content=content)
    return result.model_dump()


@mcp.tool()
async def general_suggest(
    purpose: str,
    text: str = "",
    path: str | None = None,
    options: list[str] | None = None,
    checklist: list[str] | None = None,
    output_style: str = "suggestion",
    provider: str = "gemini",
    lang: str = "id",
    instruction: str = "",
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
        provider=resolve_provider(provider),
    )
    filename = None
    content = None
    if path:
        filename, content = _read_file(path)
    result = await get_pipeline(provider).general(request=body, filename=filename, content=content)
    return result.model_dump()


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
