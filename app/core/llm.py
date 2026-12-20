from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass
from typing import Any

import httpx

from app.config import Settings
from app.core.cache import Cache, make_key


@dataclass
class LLMResult:
    text: str = ""
    tokens: int = 0
    cached: bool = False
    error: str | None = None

    @property
    def ok(self) -> bool:
        return bool(self.text) and self.error is None


class LLMClient:
    PRESETS = {
        "openrouter": "https://openrouter.ai/api/v1",
        "groq": "https://api.groq.com/openai/v1",
        "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    }

    def __init__(self, settings: Settings, cache: Cache) -> None:
        self.settings = settings
        self.cache = cache
        self.tokens_total = 0
        self.last_probe: dict[str, Any] | None = None
        self.provider = settings.llm_provider.strip().lower()
        base_url = settings.llm_base_url.rstrip("/")
        if self.provider in self.PRESETS and base_url == self.PRESETS["openrouter"]:
            base_url = self.PRESETS[self.provider]
        self.base_url = base_url

    @property
    def enabled(self) -> bool:
        return self.provider in self.PRESETS and bool(self.settings.llm_api_key)

    def status_snapshot(self) -> dict[str, Any]:
        """Safe, key-free view of the provider configuration for health pages."""
        if self.provider not in self.PRESETS:
            status = "disabled"
            detail = "No language-model provider is configured."
        elif not self.settings.llm_api_key:
            status = "missing_api_key"
            detail = "No API key reached the server process. Set the project secret GROQ_API_KEY."
        elif self.last_probe:
            status = str(self.last_probe.get("status") or "configured")
            detail = str(self.last_probe.get("detail") or "")
        else:
            status = "configured"
            detail = "API key is present; authentication has not been checked yet."
        return {
            "provider": self.provider or "none",
            "model": self.settings.llm_model or "",
            "enabled": self.enabled,
            "status": status,
            "detail": detail,
            "latency_ms": (self.last_probe or {}).get("latency_ms"),
            "model_available": (self.last_probe or {}).get("model_available"),
            "checked": bool(self.last_probe),
        }

    async def probe(self) -> dict[str, Any]:
        """Check provider authentication with a real request; never returns the key."""
        import time as _time

        snapshot = self.status_snapshot()
        if snapshot["status"] in {"disabled", "missing_api_key"}:
            self.last_probe = {"status": snapshot["status"], "detail": snapshot["detail"], "latency_ms": None}
            return {**snapshot, **self.last_probe, "checked": True}
        started = _time.perf_counter()
        headers = {"Authorization": f"Bearer {self.settings.llm_api_key}"}
        status = "provider_unavailable"
        detail = ""
        model_available: bool | None = None
        try:
            async with httpx.AsyncClient(timeout=min(float(self.settings.llm_timeout_seconds or 10.0), 10.0)) as client:
                response = await client.get(f"{self.base_url}/models", headers=headers)
            if response.status_code == 200:
                status = "ready"
                detail = "Authentication succeeded."
                try:
                    ids = {
                        str(item.get("id") or "").removeprefix("models/")
                        for item in (response.json().get("data") or [])
                        if isinstance(item, dict)
                    }
                    ids.discard("")
                    if ids:
                        model_available = self.settings.llm_model.removeprefix("models/") in ids
                        if not model_available:
                            detail = f"Authentication succeeded, but the configured model {self.settings.llm_model!r} is not in the provider model list."
                except (ValueError, TypeError):
                    pass
            elif response.status_code in {401, 403}:
                status = "auth_failed"
                detail = f"Provider rejected the API key (HTTP {response.status_code})."
            else:
                status = "provider_unavailable"
                detail = f"Provider returned HTTP {response.status_code} on the model list check."
        except httpx.HTTPError as exc:
            status = "provider_unavailable"
            detail = f"Provider could not be reached: {type(exc).__name__}."
        latency_ms = round((_time.perf_counter() - started) * 1000, 2)
        self.last_probe = {"status": status, "detail": detail, "latency_ms": latency_ms, "model_available": model_available}
        return {**snapshot, **self.last_probe, "checked": True}

    async def complete(
        self,
        prompt: str,
        system: str | None = None,
        json_mode: bool = False,
        temperature: float = 0.0,
        max_tokens: int = 900,
    ) -> LLMResult:
        if not self.enabled:
            return LLMResult(error="LLM disabled; deterministic fallback used")
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        # Reasoning models (e.g. Groq gpt-oss) spend completion tokens on
        # hidden reasoning; a small cap yields empty content. Keep JSON-mode
        # calls on the verified non-reasoning default unless configured.
        effective_max_tokens = max_tokens
        if self.provider == "groq" and "gpt-oss" in (self.settings.llm_model or ""):
            effective_max_tokens = max(max_tokens, 1024)
        key = make_key(
            "llm",
            {
                "provider": self.provider,
                "model": self.settings.llm_model,
                "messages": messages,
                "json_mode": json_mode,
                "temperature": temperature,
                "max_tokens": effective_max_tokens,
            },
        )
        cached = self.cache.get(key)
        if cached is not None:
            payload, _ = cached
            cached_tokens = int(payload.get("tokens", 0))
            self.tokens_total += cached_tokens
            return LLMResult(
                text=str(payload.get("text", "")),
                tokens=cached_tokens,
                cached=True,
            )
        request: dict[str, Any] = {
            "model": self.settings.llm_model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": effective_max_tokens,
        }
        if json_mode:
            request["response_format"] = {"type": "json_object"}
        headers = {
            "Authorization": f"Bearer {self.settings.llm_api_key}",
            "Content-Type": "application/json",
            "X-Title": "Agent Bazaar",
        }

        def _retry_wait(response: httpx.Response, attempt: int) -> float:
            retry_after = response.headers.get("Retry-After", "")
            try:
                return min(5.0, max(0.0, float(retry_after)))
            except (TypeError, ValueError):
                return min(5.0, 0.7 * (attempt + 1))

        last_error = "LLM request failed"
        for attempt in range(3):
            try:
                async with httpx.AsyncClient(timeout=self.settings.llm_timeout_seconds) as client:
                    response = await client.post(
                        f"{self.base_url}/chat/completions",
                        headers=headers,
                        json=request,
                    )
                if response.status_code == 429 or response.status_code >= 500:
                    last_error = f"LLM request failed: HTTP {response.status_code}"
                    if attempt < 2:
                        await asyncio.sleep(_retry_wait(response, attempt))
                        continue
                    return LLMResult(error=last_error)
                response.raise_for_status()
                data = response.json()
            except httpx.HTTPStatusError as exc:
                status = exc.response.status_code if exc.response is not None else 0
                last_error = f"LLM request failed: HTTP {status}"
                if (status == 429 or status >= 500) and attempt < 2:
                    await asyncio.sleep(_retry_wait(exc.response, attempt))
                    continue
                return LLMResult(error=last_error)
            except (httpx.HTTPError, KeyError, ValueError, TypeError) as exc:
                return LLMResult(error=f"LLM request failed: {exc}")
            text = data["choices"][0]["message"]["content"] or ""
            usage = data.get("usage") or {}
            tokens = int(usage.get("prompt_tokens", 0)) + int(usage.get("completion_tokens", 0))
            self.tokens_total += tokens
            self.cache.set(key, {"text": text, "tokens": tokens}, source="llm")
            return LLMResult(text=text, tokens=tokens)
        return LLMResult(error=last_error)

    @staticmethod
    def parse_json_object(text: str) -> dict[str, Any] | None:
        if not text:
            return None
        candidate = text.strip()
        fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", candidate, re.S)
        if fenced:
            candidate = fenced.group(1)
        else:
            start = candidate.find("{")
            end = candidate.rfind("}")
            if start >= 0 and end > start:
                candidate = candidate[start : end + 1]
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError:
            return None
        return parsed if isinstance(parsed, dict) else None


async def gather_with_timeout(coros: list[Any], timeout: float) -> list[Any]:
    if not coros:
        return []
    return await asyncio.wait_for(asyncio.gather(*coros), timeout=timeout)
