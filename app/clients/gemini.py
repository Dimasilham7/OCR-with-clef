"""Direct Gemini API client (API key) — simple connect, no CLI OAuth."""

from __future__ import annotations

import asyncio
import logging
import mimetypes
from typing import Any

from app.clients.gemini_cli import GeminiCliError, extract_json_object
from app.config import Settings

logger = logging.getLogger(__name__)

# Re-export so routes can catch one error type
GeminiError = GeminiCliError


class GeminiClient:
    """google-genai SDK wrapper. Set GEMINI_API_KEY in .env and go."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._client = None

    @property
    def api_key(self) -> str:
        return self.settings.resolved_gemini_api_key()

    def available(self) -> bool:
        return bool(self.api_key)

    def binary_available(self) -> bool:
        return self.available()

    def logged_in(self) -> bool:
        return self.available()

    def _get_client(self):
        if self._client is None:
            if not self.api_key:
                raise GeminiError(
                    "GEMINI_API_KEY is not set. Get a key at https://aistudio.google.com/apikey "
                    "(login with office Google account), then put it in .env",
                    status_code=401,
                )
            from google import genai

            self._client = genai.Client(api_key=self.api_key)
        return self._client

    async def run(
        self,
        prompt: str,
        *,
        files: list[tuple[str, bytes]] | None = None,
        model: str | None = None,
        timeout: float | None = None,
        stage: str | None = None,
    ) -> str:
        model = (model or self.settings.gemini_model_for(stage) or "gemini-3.5-flash-lite").strip()
        timeout = float(timeout if timeout is not None else self.settings.gemini_timeout)

        def _call() -> str:
            from google.genai import types

            client = self._get_client()
            parts: list[Any] = [types.Part.from_text(text=prompt)]
            for filename, content in files or []:
                mime, _ = mimetypes.guess_type(filename)
                mime = mime or "application/octet-stream"
                parts.append(
                    types.Part.from_bytes(data=content, mime_type=mime)
                )
            contents = [types.Content(role="user", parts=parts)]
            try:
                response = client.models.generate_content(
                    model=model,
                    contents=contents,
                    config=types.GenerateContentConfig(
                        temperature=0.4,
                        max_output_tokens=8192,
                    ),
                )
            except Exception as exc:  # noqa: BLE001
                raise self._map_error(exc) from exc
            text = getattr(response, "text", None)
            if isinstance(text, str) and text.strip():
                return text.strip()
            # fallback: stitch candidates
            try:
                cands = response.candidates or []
                chunks: list[str] = []
                for c in cands:
                    content = getattr(c, "content", None)
                    for part in getattr(content, "parts", None) or []:
                        t = getattr(part, "text", None)
                        if t:
                            chunks.append(t)
                if chunks:
                    return "\n".join(chunks).strip()
            except Exception:  # noqa: BLE001
                pass
            return str(response)

        try:
            return await asyncio.wait_for(asyncio.to_thread(_call), timeout=timeout)
        except asyncio.TimeoutError as exc:
            raise GeminiError(
                f"Gemini API timed out after {timeout}s",
                status_code=504,
            ) from exc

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
                "Gemini API returned no parseable JSON object",
                status_code=502,
                payload={"text": text[:2000]},
            )
        return data

    @staticmethod
    def _map_error(exc: Exception) -> GeminiError:
        msg = str(exc)
        lower = msg.lower()
        status = 502
        if any(x in lower for x in ("api key", "unauthenticated", "401", "permission")):
            status = 401
        elif any(x in lower for x in ("quota", "rate", "429", "resource exhausted")):
            status = 429
        return GeminiError(f"Gemini API error: {msg[:800]}", status_code=status)
