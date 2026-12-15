"""Gemini CLI client — OAuth via office Google account (no API key)."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any, Callable, Awaitable

from app.config import Settings

logger = logging.getLogger(__name__)

JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", re.IGNORECASE)


class GeminiCliError(Exception):
    """Raised when Gemini CLI fails or is not configured."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        payload: Any = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload


def extract_json_object(text: str) -> dict[str, Any] | None:
    """Pull the first JSON object from model text (fenced or raw)."""
    cleaned = (text or "").strip()
    if not cleaned:
        return None
    candidates: list[str] = []
    fence = JSON_FENCE_RE.search(cleaned)
    if fence:
        candidates.append(fence.group(1))
    brace = re.search(r"\{[\s\S]*\}", cleaned)
    if brace:
        candidates.append(brace.group(0))
    # whole string might already be JSON
    candidates.append(cleaned)
    for raw in candidates:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict):
            return data
    return None


class GeminiCliClient:
    """Async wrapper around the `gemini` CLI (Login with Google)."""

    def __init__(
        self,
        settings: Settings,
        *,
        runner: Callable[..., Awaitable[tuple[int, str, str]]] | None = None,
    ) -> None:
        self.settings = settings
        self._runner = runner

    @property
    def cli_path(self) -> str:
        return (self.settings.gemini_cli_path or "gemini").strip() or "gemini"

    def binary_available(self) -> bool:
        return shutil.which(self.cli_path) is not None

    def logged_in(self) -> bool:
        """Best-effort: OAuth creds file created by Gemini CLI."""
        home = Path.home() / ".gemini"
        for name in ("oauth_creds.json", "google_accounts.json", "credentials.json"):
            if (home / name).exists():
                return True
        # Some versions store under settings or keychain; treat settings + binary as soft ok
        return False

    def available(self) -> bool:
        return self.binary_available() and (
            self.logged_in() or bool(os.environ.get("GEMINI_API_KEY"))
        )

    async def run(
        self,
        prompt: str,
        *,
        files: list[tuple[str, bytes]] | None = None,
        model: str | None = None,
        timeout: float | None = None,
        stage: str | None = None,
    ) -> str:
        """
        Run Gemini CLI headlessly.

        `files` is a list of (filename, content_bytes). Files are written into a
        temp cwd and referenced as @filename in the prompt.
        """
        model = (model or self.settings.gemini_model_for(stage) or "").strip() or None
        timeout = float(timeout if timeout is not None else self.settings.gemini_timeout)

        with tempfile.TemporaryDirectory(prefix="gemini_cli_") as tmp:
            tmp_path = Path(tmp)
            file_refs: list[str] = []
            for filename, content in files or []:
                safe = Path(filename).name or "upload.bin"
                # avoid collisions
                dest = tmp_path / safe
                if dest.exists():
                    dest = tmp_path / f"{dest.stem}_{len(file_refs)}{dest.suffix}"
                dest.write_bytes(content)
                file_refs.append(f"@{dest.name}")

            full_prompt = prompt.strip()
            if file_refs:
                full_prompt = f"{full_prompt}\n\nAttached files:\n" + "\n".join(file_refs)

            cmd = [
                self.cli_path,
                "-p",
                full_prompt,
                "--output-format",
                "json",
                "--yolo",
            ]
            if model:
                cmd.extend(["-m", model])

            env = os.environ.copy()
            if self.settings.google_cloud_project:
                env["GOOGLE_CLOUD_PROJECT"] = self.settings.google_cloud_project
                env.setdefault("GOOGLE_CLOUD_PROJECT_ID", self.settings.google_cloud_project)

            if self._runner is not None:
                code, stdout, stderr = await self._runner(
                    cmd, cwd=str(tmp_path), env=env, timeout=timeout
                )
            else:
                code, stdout, stderr = await self._exec(
                    cmd, cwd=str(tmp_path), env=env, timeout=timeout
                )

            if code != 0:
                combined = (stderr or stdout or "").strip()
                status = self._classify_error(combined)
                raise GeminiCliError(
                    f"Gemini CLI failed (exit {code}): {combined[:800] or 'no output'}",
                    status_code=status,
                    payload={"stdout": stdout, "stderr": stderr},
                )

            return self._parse_cli_stdout(stdout)

    async def run_json(
        self,
        prompt: str,
        *,
        files: list[tuple[str, bytes]] | None = None,
        model: str | None = None,
        timeout: float | None = None,
        stage: str | None = None,
    ) -> dict[str, Any]:
        text = await self.run(prompt, files=files, model=model, timeout=timeout, stage=stage)
        data = extract_json_object(text)
        if data is None:
            raise GeminiCliError(
                "Gemini CLI returned no parseable JSON object",
                status_code=502,
                payload={"text": text[:2000]},
            )
        return data

    async def _exec(
        self,
        cmd: list[str],
        *,
        cwd: str,
        env: dict[str, str],
        timeout: float,
    ) -> tuple[int, str, str]:
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                cwd=cwd,
                env=env,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except FileNotFoundError as exc:
            raise GeminiCliError(
                f"Gemini CLI not found at '{self.cli_path}'. "
                "Install with: npm install -g @google/gemini-cli",
                status_code=503,
            ) from exc

        try:
            stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError as exc:
            proc.kill()
            await proc.communicate()
            raise GeminiCliError(
                f"Gemini CLI timed out after {timeout}s",
                status_code=504,
            ) from exc

        stdout = (stdout_b or b"").decode("utf-8", errors="replace")
        stderr = (stderr_b or b"").decode("utf-8", errors="replace")
        return int(proc.returncode or 0), stdout, stderr

    @staticmethod
    def _parse_cli_stdout(stdout: str) -> str:
        """CLI --output-format json wraps the model reply; unwrap when possible."""
        text = (stdout or "").strip()
        if not text:
            return ""
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            return text
        if isinstance(payload, dict):
            for key in ("response", "text", "output", "content", "result"):
                val = payload.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()
            # nested message
            msg = payload.get("message")
            if isinstance(msg, dict) and isinstance(msg.get("content"), str):
                return msg["content"].strip()
        return text

    @staticmethod
    def _classify_error(message: str) -> int:
        lower = (message or "").lower()
        if any(x in lower for x in ("auth", "login", "oauth", "unauthorized", "not logged")):
            return 401
        if any(x in lower for x in ("quota", "rate limit", "429", "resource exhausted")):
            return 429
        return 502
