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


class OpenAIProvider(BaseAIProvider):
    name = "openai"

    def is_configured(self) -> bool:
        return bool(settings.OPENAI_API_KEY and settings.OPENAI_API_KEY.strip())

    def get_selected_model(self) -> str:
        return settings.OPENAI_MODEL or "gpt-4o-mini"

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {settings.OPENAI_API_KEY.strip()}",
            "Content-Type": "application/json",
        }

    async def list_available_models(self, timeout: float = 10.0) -> List[str]:
        if not self.is_configured():
            return []
        key_hash = hashlib.sha256(settings.OPENAI_API_KEY.encode("utf-8")).hexdigest()[:16]
        cached = _MODEL_CACHE.get(key_hash)
        now = time.time()
        if cached and (now - cached[0]) < _CACHE_TTL_SECONDS:
            return cached[1]

        url = "https://api.openai.com/v1/models"
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(url, headers=self._headers())
            if resp.status_code in {401, 403}:
                raise ProviderError("OpenAI API key is invalid or unauthorized.", error_type="auth_error", status_code=resp.status_code, retryable=False)
            if resp.status_code != 200:
                return []
            data = resp.json()
            models = [m["id"] for m in data.get("data", []) if "id" in m]
            _MODEL_CACHE[key_hash] = (now, models)
            return models

    def _pick_fallback_model(self, available: List[str]) -> str:
        preferred = ["gpt-4o-mini", "gpt-4.1-mini", "gpt-4o", "gpt-4-turbo"]
        for candidate in preferred:
            if candidate in available:
                return candidate
        gpt_models = [m for m in available if m.startswith("gpt-4")]
        return gpt_models[0] if gpt_models else available[0]

    async def _raw_request(
        self,
        prompt: str,
        system_prompt: str,
        model: str,
        timeout: float,
    ) -> str:
        url = "https://api.openai.com/v1/chat/completions"
        payload = {
            "model": model,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.25,
        }
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(url, json=payload, headers=self._headers())

        if resp.status_code == 200:
            data = resp.json()
            choices = data.get("choices", [])
            if not choices:
                raise ProviderError("OpenAI returned no choices.", error_type="empty_response", retryable=True)
            return choices[0].get("message", {}).get("content", "")

        if resp.status_code == 429:
            raise ProviderError("OpenAI API rate limit exceeded.", error_type="rate_limit", status_code=429, retryable=True)
        if resp.status_code in {500, 502, 503, 504}:
            raise ProviderError(
                f"OpenAI temporary server error (HTTP {resp.status_code}).",
                error_type="server_error",
                status_code=resp.status_code,
                retryable=True,
            )
        if resp.status_code in {401, 403}:
            raise ProviderError("OpenAI API authentication failed.", error_type="auth_error", status_code=resp.status_code, retryable=False)

        err_detail = ""
        try:
            err_detail = resp.json().get("error", {}).get("message", "")
        except Exception:
            err_detail = resp.text[:200]
        raise ProviderError(
            f"OpenAI API error (HTTP {resp.status_code}): {sanitize_error_text(err_detail)}",
            error_type="api_error",
            status_code=resp.status_code,
            retryable=False,
        )
