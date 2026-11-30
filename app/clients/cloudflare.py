from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)


class CloudflareAIError(Exception):
    """Raised when Cloudflare Workers AI returns an error."""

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


class CloudflareAIClient:
    """Async REST client for Cloudflare Workers AI."""

    def __init__(
        self,
        settings: Settings,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.settings = settings
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(settings.cloudflare_timeout)
        )
        self.base_url = (
            f"https://api.cloudflare.com/client/v4/accounts/"
            f"{settings.cloudflare_account_id}/ai"
        )

    @property
    def configured(self) -> bool:
        return bool(
            self.settings.cloudflare_account_id and self.settings.cloudflare_api_token
        )

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.settings.cloudflare_api_token}",
        }

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def _request_json(
        self,
        method: str,
        url: str,
        *,
        json: dict[str, Any] | None = None,
        files: list[tuple[str, Any]] | None = None,
        data: dict[str, Any] | None = None,
        max_retries: int = 2,
    ) -> dict[str, Any]:
        if not self.configured:
            raise CloudflareAIError(
                "CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN must be set"
            )

        last_error: Exception | None = None
        for attempt in range(max_retries + 1):
            try:
                response = await self._client.request(
                    method,
                    url,
                    headers=self._headers(),
                    json=json,
                    files=files,
                    data=data,
                )
            except httpx.HTTPError as exc:
                last_error = exc
                if attempt < max_retries:
                    await asyncio.sleep(0.5 * (attempt + 1))
                    continue
                raise CloudflareAIError(f"Network error calling Cloudflare: {exc}") from exc

            if response.status_code == 429:
                if attempt < max_retries:
                    retry_after = float(response.headers.get("Retry-After", "2"))
                    await asyncio.sleep(min(retry_after, 10.0))
                    continue
                raise CloudflareAIError(
                    "Cloudflare Workers AI rate/quota limit exceeded (429)",
                    status_code=429,
                    payload=_safe_json(response),
                )

            if response.status_code >= 400:
                payload = _safe_json(response)
                message = _extract_error_message(payload) or response.text[:500]
                raise CloudflareAIError(
                    f"Cloudflare API error ({response.status_code}): {message}",
                    status_code=response.status_code,
                    payload=payload,
                )

            payload = _safe_json(response)
            if isinstance(payload, dict) and payload.get("success") is False:
                message = _extract_error_message(payload) or "Unknown Workers AI error"
                raise CloudflareAIError(message, status_code=response.status_code, payload=payload)
            return payload if isinstance(payload, dict) else {"result": payload}

        raise CloudflareAIError(f"Request failed after retries: {last_error}")

    async def to_markdown(
        self,
        *,
        filename: str,
        content: bytes,
        content_type: str | None = None,
    ) -> dict[str, Any]:
        """Convert a document to markdown via Workers AI toMarkdown."""
        url = f"{self.base_url}/tomarkdown"
        files = [
            (
                "files",
                (filename, content, content_type or "application/octet-stream"),
            )
        ]
        payload = await self._request_json("POST", url, files=files)
        results = payload.get("result") or []
        if not results:
            return {"data": "", "format": "error", "error": "Empty toMarkdown response"}
        return results[0]

    async def run_model(self, model_id: str, body: dict[str, Any]) -> dict[str, Any]:
        url = f"{self.base_url}/run/{model_id}"
        headers = {**self._headers(), "Content-Type": "application/json"}
        # Use request with json via custom path to keep Content-Type
        if not self.configured:
            raise CloudflareAIError(
                "CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN must be set"
            )

        last_error: Exception | None = None
        for attempt in range(3):
            try:
                response = await self._client.post(url, headers=headers, json=body)
            except httpx.HTTPError as exc:
                last_error = exc
                if attempt < 2:
                    await asyncio.sleep(0.5 * (attempt + 1))
                    continue
                raise CloudflareAIError(f"Network error calling Cloudflare: {exc}") from exc

            if response.status_code == 429 and attempt < 2:
                retry_after = float(response.headers.get("Retry-After", "2"))
                await asyncio.sleep(min(retry_after, 10.0))
                continue

            if response.status_code >= 400:
                payload = _safe_json(response)
                message = _extract_error_message(payload) or response.text[:500]
                raise CloudflareAIError(
                    f"Cloudflare API error ({response.status_code}): {message}",
                    status_code=response.status_code,
                    payload=payload,
                )

            payload = _safe_json(response)
            if isinstance(payload, dict) and payload.get("success") is False:
                message = _extract_error_message(payload) or "Unknown Workers AI error"
                raise CloudflareAIError(
                    message,
                    status_code=response.status_code,
                    payload=payload,
                )
            return payload if isinstance(payload, dict) else {"result": payload}

        raise CloudflareAIError(f"Request failed after retries: {last_error}")

    async def run_clairic(
        self,
        *,
        fields: dict[str, Any],
        state: str = "",
        images: list[dict[str, str] | str] | None = None,
        documents: list[dict[str, str] | str] | None = None,
        reference_date: str | None = None,
    ) -> dict[str, Any]:
        """
        Call Cloudflare Clairic (System One extraction).

        Returns the full result dict including `answers`, `usage`, etc.
        """
        if not fields:
            raise CloudflareAIError("Clairic requires at least one field")
        if not (state or "").strip() and not images and not documents:
            raise CloudflareAIError(
                "Clairic requires non-empty state and/or images/documents"
            )

        body: dict[str, Any] = {
            "model": self.settings.clairic_selector,
            "state": state or "",
            "fields": fields,
        }
        if images:
            body["images"] = images[:4]
        if documents:
            body["documents"] = documents[:4]
        if reference_date:
            body["reference_date"] = reference_date

        payload = await self.run_model(self.settings.clairic_model_id, body)
        result = payload.get("result", payload)
        if isinstance(result, dict) and "answers" in result:
            return result
        if isinstance(result, dict):
            return {
                "answers": result.get("answers", result),
                "model": result.get("model"),
                "usage": result.get("usage"),
            }
        raise CloudflareAIError("Unexpected Clairic response shape", payload=payload)

    async def run_text_llm(
        self,
        *,
        system: str,
        user: str,
        max_tokens: int = 1024,
        temperature: float = 0.2,
    ) -> str:
        """Optional System Two LLM — used only for short explanation narratives."""
        model = self.settings.text_llm_model
        body = {
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        payload = await self.run_model(model, body)
        return _extract_text_response(payload)

    async def run_clef(
        self,
        *,
        state: str | dict[str, Any] | list[Any],
        questions: dict[str, Any],
        images: list[dict[str, str] | str] | None = None,
    ) -> dict[str, Any]:
        """Call Cloudflare Clef (System One decision) and return answers."""
        body: dict[str, Any] = {
            "model": self.settings.clef_selector,
            "state": state,
            "questions": questions,
        }
        if images:
            body["images"] = images[:4]

        payload = await self.run_model(self.settings.clef_model_id, body)
        result = payload.get("result", payload)
        if isinstance(result, dict) and "answers" in result:
            return result
        if isinstance(result, dict):
            return {"answers": result.get("answers", result), "model": result.get("model")}
        raise CloudflareAIError("Unexpected Clef response shape", payload=payload)


def _safe_json(response: httpx.Response) -> Any:
    try:
        return response.json()
    except Exception:
        return {"raw": response.text}


def _extract_error_message(payload: Any) -> str | None:
    if not isinstance(payload, dict):
        return None
    errors = payload.get("errors")
    if isinstance(errors, list) and errors:
        first = errors[0]
        if isinstance(first, dict):
            return str(first.get("message") or first)
        return str(first)
    for key in ("error", "message"):
        if payload.get(key):
            return str(payload[key])
    return None


def _extract_text_response(payload: dict[str, Any]) -> str:
    result = payload.get("result", payload)
    if isinstance(result, str):
        return result.strip()
    if not isinstance(result, dict):
        return str(result).strip()

    # OpenAI-compatible choices
    choices = result.get("choices")
    if isinstance(choices, list) and choices:
        message = choices[0].get("message") if isinstance(choices[0], dict) else None
        if isinstance(message, dict):
            content = message.get("content")
            if isinstance(content, str):
                return content.strip()
            if isinstance(content, list):
                parts = []
                for part in content:
                    if isinstance(part, dict) and part.get("type") == "text":
                        parts.append(str(part.get("text") or ""))
                return "\n".join(parts).strip()

    for key in ("response", "description", "text", "output", "content"):
        value = result.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()

    return str(result).strip()
