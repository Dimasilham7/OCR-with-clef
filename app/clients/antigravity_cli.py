"""Antigravity CLI (`agy`) — Google OAuth without API key.

Google deprecated Gemini CLI personal OAuth (June 2026). Official replacement:
https://antigravity.google — binary `agy`, Login with Google once, then headless `-p`.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any, Awaitable, Callable

from app.clients.gemini_cli import GeminiCliError, extract_json_object
from app.config import Settings

logger = logging.getLogger(__name__)

GeminiError = GeminiCliError


class AntigravityCliClient:
    """Async wrapper around `agy` (Antigravity CLI) with cached Google OAuth."""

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
        configured = (self.settings.antigravity_cli_path or "").strip()
        if configured:
            return configured
        # Windows default install location
        win = Path(os.environ.get("LOCALAPPDATA", "")) / "agy" / "bin" / "agy.exe"
        if win.exists():
            return str(win)
        return "agy"

    def binary_available(self) -> bool:
        path = self.cli_path
        if Path(path).is_file():
            return True
        return shutil.which(path) is not None

    def logged_in(self) -> bool:
        """Best-effort: Antigravity stores OAuth in OS keyring; look for local session traces."""
        home = Path.home() / ".gemini" / "antigravity-cli"
        if not home.is_dir():
            return False
        for name in (
            "antigravity-oauth-token",
            "oauth_creds.json",
            "credentials.json",
            "state.json",
            "settings.json",
            "conversation_summaries.db",
            "jetski_state.pbtxt",
        ):
            if (home / name).exists():
                return True
        return False

    def available(self) -> bool:
        # On Windows, token lives in Credential Manager; settings/session files imply login done.
        return self.binary_available() and self.logged_in()

    async def run(
        self,
        prompt: str,
        *,
        files: list[tuple[str, bytes]] | None = None,
        model: str | None = None,
        timeout: float | None = None,
        stage: str | None = None,
    ) -> str:
        model = (model or self.settings.gemini_model_for(stage) or "").strip() or None
        timeout = float(timeout if timeout is not None else self.settings.gemini_timeout)

        with tempfile.TemporaryDirectory(prefix="agy_cli_") as tmp:
            tmp_path = Path(tmp)
            refs: list[str] = []
            for filename, content in files or []:
                safe = Path(filename).name or "upload.bin"
                dest = tmp_path / safe
                if dest.exists():
                    dest = tmp_path / f"{dest.stem}_{len(refs)}{dest.suffix}"
                dest.write_bytes(content)
                refs.append(str(dest))

            full_prompt = prompt.strip()
            if refs:
                full_prompt += "\n\nAttached local files (read these paths):\n" + "\n".join(
                    refs
                )

            # -p / --print takes the prompt as its value (not a separate -p flag + --print)
            cmd = [
                self.cli_path,
                "--output-format",
                "json",
                "--print-timeout",
                f"{int(max(timeout, 1))}s",
                "--dangerously-skip-permissions",
                "--print",
                full_prompt,
            ]
            if model:
                cmd.extend(["--model", model])
            # Always pass effort: otherwise agy's own (personal) default applies
            cmd.extend(["--effort", self.settings.gemini_effort_for(stage)])

            env = os.environ.copy()
            # Ensure we do NOT fall into API-key provider mode accidentally
            env.pop("GEMINI_API_KEY", None)
            env.pop("GOOGLE_API_KEY", None)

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
                raise GeminiError(
                    f"Antigravity CLI failed (exit {code}): {combined[:800] or 'no output'}",
                    status_code=status,
                    payload={"stdout": stdout, "stderr": stderr},
                )
            return self._parse_stdout(stdout)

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
            raise GeminiError(
                "Antigravity CLI returned no parseable JSON object",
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
            raise GeminiError(
                f"Antigravity CLI not found at '{self.cli_path}'. "
                "Install (PowerShell): irm https://antigravity.google/cli/install.ps1 | iex",
                status_code=503,
            ) from exc

        try:
            stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError as exc:
            proc.kill()
            await proc.communicate()
            raise GeminiError(
                f"Antigravity CLI timed out after {timeout}s",
                status_code=504,
            ) from exc

        stdout = (stdout_b or b"").decode("utf-8", errors="replace")
        stderr = (stderr_b or b"").decode("utf-8", errors="replace")
        return int(proc.returncode or 0), stdout, stderr

    @staticmethod
    def _parse_stdout(stdout: str) -> str:
        text = (stdout or "").strip()
        if not text:
            return ""
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            return text
        if isinstance(payload, dict):
            # Antigravity JSON often: {status, response}
            for key in ("response", "text", "output", "content", "result"):
                val = payload.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()
            if payload.get("status") and payload.get("error"):
                return json.dumps(payload)
        return text

    @staticmethod
    def _classify_error(message: str) -> int:
        lower = (message or "").lower()
        if any(
            x in lower
            for x in (
                "auth",
                "login",
                "oauth",
                "unauthorized",
                "not logged",
                "unsupported_client",
                "sign in",
            )
        ):
            return 401
        if any(x in lower for x in ("quota", "rate limit", "429", "resource exhausted")):
            return 429
        return 502
