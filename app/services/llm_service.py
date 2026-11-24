"""LLM wrapper over the Gemini / OpenAI / Anthropic REST APIs.

generate_json() returns parsed JSON from whichever provider is set in config.
Calling the REST APIs over httpx keeps us from pulling in three SDKs. If no key
is set, enabled is False and callers use their own fallback.
"""
from __future__ import annotations

import json
import logging
from typing import Any

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)


class LLMError(RuntimeError):
    """Raised when the LLM call fails or returns unusable output."""


def _extract_json(text: str) -> Any:
    """Parse JSON from a model response, tolerating code fences / stray prose."""
    text = (text or "").strip()
    if not text:
        raise LLMError("empty LLM response")
    # Strip ```json ... ``` fences if present.
    if text.startswith("```"):
        text = text.strip("`")
        if text.lstrip().lower().startswith("json"):
            text = text.lstrip()[4:]
    # Find the outermost JSON object/array.
    for opener, closer in (("{", "}"), ("[", "]")):
        start = text.find(opener)
        end = text.rfind(closer)
        if start != -1 and end != -1 and end > start:
            try:
                return json.loads(text[start : end + 1])
            except json.JSONDecodeError:
                continue
    raise LLMError(f"could not parse JSON from LLM response: {text[:200]!r}")


class LLMService:
    def __init__(self, settings: Settings, client: httpx.AsyncClient):
        self.settings = settings
        self.client = client

    @property
    def enabled(self) -> bool:
        return self.settings.llm_enabled

    async def generate_json(
        self, system: str, user: str, *, temperature: float = 0.2
    ) -> Any:
        """Send a prompt and return parsed JSON. Raises LLMError on failure."""
        if not self.enabled:
            raise LLMError("LLM is not configured (no API key)")

        provider = self.settings.llm_provider
        try:
            if provider == "gemini":
                raw = await self._call_gemini(system, user, temperature)
            elif provider == "openai":
                raw = await self._call_openai(system, user, temperature)
            elif provider == "anthropic":
                raw = await self._call_anthropic(system, user, temperature)
            else:  # pragma: no cover - guarded by config validation
                raise LLMError(f"unknown LLM provider: {provider}")
        except httpx.HTTPError as exc:
            raise LLMError(f"LLM request failed: {exc}") from exc

        return _extract_json(raw)

    # --- Gemini -------------------------------------------------------------
    async def _call_gemini(self, system: str, user: str, temperature: float) -> str:
        model = self.settings.gemini_model
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:generateContent"
        )
        payload = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {
                "temperature": temperature,
                "responseMimeType": "application/json",
            },
        }
        resp = await self.client.post(
            url,
            params={"key": self.settings.gemini_api_key},
            json=payload,
            timeout=self.settings.http_timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        try:
            return data["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError) as exc:
            raise LLMError(f"unexpected Gemini response: {data}") from exc

    # --- OpenAI -------------------------------------------------------------
    async def _call_openai(self, system: str, user: str, temperature: float) -> str:
        url = "https://api.openai.com/v1/chat/completions"
        payload = {
            "model": self.settings.openai_model,
            "temperature": temperature,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        resp = await self.client.post(
            url,
            headers={"Authorization": f"Bearer {self.settings.openai_api_key}"},
            json=payload,
            timeout=self.settings.http_timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError) as exc:
            raise LLMError(f"unexpected OpenAI response: {data}") from exc

    # --- Anthropic ----------------------------------------------------------
    async def _call_anthropic(self, system: str, user: str, temperature: float) -> str:
        url = "https://api.anthropic.com/v1/messages"
        payload = {
            "model": self.settings.anthropic_model,
            "max_tokens": 2048,
            "temperature": temperature,
            "system": system + "\nRespond with a single valid JSON value only.",
            "messages": [{"role": "user", "content": user}],
        }
        resp = await self.client.post(
            url,
            headers={
                "x-api-key": self.settings.anthropic_api_key,
                "anthropic-version": "2023-06-01",
            },
            json=payload,
            timeout=self.settings.http_timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        try:
            return data["content"][0]["text"]
        except (KeyError, IndexError) as exc:
            raise LLMError(f"unexpected Anthropic response: {data}") from exc
