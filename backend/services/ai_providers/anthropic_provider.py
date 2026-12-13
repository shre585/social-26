import hashlib
import time
from typing import List, Tuple
import httpx
from backend.config import settings
from backend.services.ai_providers.base_provider import (
    BaseAIProvider,
    ProviderError,
    sanitize_error_text,
)

_MODEL_CACHE: dict[str, Tuple[float, List[str]]] = {}
_CACHE_TTL_SECONDS = 300.0


class AnthropicProvider(BaseAIProvider):
    name = "anthropic"

    def is_configured(self) -> bool:
        return bool(settings.ANTHROPIC_API_KEY and settings.ANTHROPIC_API_KEY.strip())

    def get_selected_model(self) -> str:
        return settings.ANTHROPIC_MODEL or "claude-3-5-sonnet-20241022"

    def _headers(self) -> dict[str, str]:
        return {
            "x-api-key": settings.ANTHROPIC_API_KEY.strip(),
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }

    async def list_available_models(self, timeout: float = 10.0) -> List[str]:
        if not self.is_configured():
            return []
        key_hash = hashlib.sha256(settings.ANTHROPIC_API_KEY.encode("utf-8")).hexdigest()[:16]
        cached = _MODEL_CACHE.get(key_hash)
        now = time.time()
        if cached and (now - cached[0]) < _CACHE_TTL_SECONDS:
            return cached[1]

        url = "https://api.anthropic.com/v1/models"
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(url, headers=self._headers())
            if resp.status_code in {401, 403}:
                raise ProviderError("Anthropic API key is invalid or unauthorized.", error_type="auth_error", status_code=resp.status_code, retryable=False)
            if resp.status_code != 200:
                return []
            data = resp.json()
            models = [m["id"] for m in data.get("data", []) if "id" in m]
            _MODEL_CACHE[key_hash] = (now, models)
            return models

    def _pick_fallback_model(self, available: List[str]) -> str:
        preferred = [
            "claude-3-7-sonnet-latest",
            "claude-3-5-sonnet-20241022",
            "claude-3-5-haiku-20241022",
        ]
        for candidate in preferred:
            if candidate in available:
                return candidate
        claude_models = [m for m in available if "claude" in m]
        return claude_models[0] if claude_models else available[0]

    async def _raw_request(
        self,
        prompt: str,
        system_prompt: str,
        model: str,
        timeout: float,
    ) -> str:
        url = "https://api.anthropic.com/v1/messages"
        payload = {
            "model": model,
            "system": system_prompt,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": 8192,
            "temperature": 0.25,
        }
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(url, json=payload, headers=self._headers())

        if resp.status_code == 200:
            data = resp.json()
            parts = data.get("content", [])
            if not parts:
                raise ProviderError("Anthropic returned empty content.", error_type="empty_response", retryable=True)
            return parts[0].get("text", "")

        if resp.status_code == 429:
            raise ProviderError("Anthropic API rate limit exceeded.", error_type="rate_limit", status_code=429, retryable=True)
        if resp.status_code in {500, 502, 503, 504, 529}:
            raise ProviderError(
                f"Anthropic temporary server error (HTTP {resp.status_code}).",
                error_type="server_error",
                status_code=resp.status_code,
                retryable=True,
            )
        if resp.status_code in {401, 403}:
            raise ProviderError("Anthropic API authentication failed.", error_type="auth_error", status_code=resp.status_code, retryable=False)

        err_detail = ""
        try:
            err_detail = resp.json().get("error", {}).get("message", "")
        except Exception:
            err_detail = resp.text[:200]
        raise ProviderError(
            f"Anthropic API error (HTTP {resp.status_code}): {sanitize_error_text(err_detail)}",
            error_type="api_error",
            status_code=resp.status_code,
            retryable=False,
        )
