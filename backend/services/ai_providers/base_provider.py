import asyncio
import json
import logging
import random
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Type
import httpx
from pydantic import BaseModel, Field, ValidationError, field_validator

logger = logging.getLogger("repurposer.ai")


class AITopicCandidate(BaseModel):
    """Structured schema for a single topic clip suggested by AI."""
    topic: str = Field(..., min_length=1)
    subtopic: str = Field(default="")
    start: float = Field(..., ge=0.0)
    end: float = Field(..., gt=0.0)
    title: str = Field(..., min_length=1)
    hook: str = Field(default="")
    caption: str = Field(default="")
    hashtags: List[str] = Field(default_factory=list)
    keywords: List[str] = Field(default_factory=list)
    key_points: List[str] = Field(default_factory=list)
    importance: float = Field(default=0.8, ge=0.0, le=1.0)
    reason: str = Field(default="")
    confidence: float = Field(default=0.85, ge=0.0, le=1.0)

    @field_validator("end")
    @classmethod
    def check_end_gt_start(cls, v: float, info) -> float:
        start = info.data.get("start", 0.0)
        if v <= start:
            raise ValueError("Clip end timestamp must be greater than start timestamp.")
        return v


class AITopicAnalysisResponse(BaseModel):
    """Validated structured response for transcript chunk topic analysis."""
    summary: str = Field(default="")
    keywords: List[str] = Field(default_factory=list)
    topics: List[AITopicCandidate] = Field(default_factory=list)
    confidence_warning: Optional[str] = None


class ProviderError(Exception):
    """Normalized AI provider error that never exposes secret credentials."""

    def __init__(
        self,
        message: str,
        error_type: str = "api_error",
        status_code: Optional[int] = None,
        retryable: bool = False,
    ):
        super().__init__(message)
        self.message = message
        self.error_type = error_type
        self.status_code = status_code
        self.retryable = retryable


def sanitize_error_text(text: str) -> str:
    """Ensure API keys or bearer tokens are never echoed in logs or errors."""
    if not text:
        return ""
    import re
    cleaned = re.sub(r"(key|token|api_key)=[^&\s\"']+", r"\1=[REDACTED]", text, flags=re.IGNORECASE)
    cleaned = re.sub(r"Bearer\s+[A-Za-z0-9\-\._~\+\/]+=*", "Bearer [REDACTED]", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"sk-[A-Za-z0-9\-_]{10,}", "[REDACTED_KEY]", cleaned)
    cleaned = re.sub(r"AIza[0-9A-Za-z\-_]{20,}", "[REDACTED_KEY]", cleaned)
    return cleaned


def extract_json_from_text(text: str) -> Optional[Dict[str, Any]]:
    """Clean markdown fences and extract the first valid JSON object."""
    if not text or not isinstance(text, str):
        return None
    cleaned = text.strip()
    if cleaned.startswith("```json"):
        cleaned = cleaned[7:]
    elif cleaned.startswith("```"):
        cleaned = cleaned[3:]
    if cleaned.endswith("```"):
        cleaned = cleaned[:-3]
    cleaned = cleaned.strip()

    first_brace = cleaned.find("{")
    last_brace = cleaned.rfind("}")
    if first_brace != -1 and last_brace != -1 and last_brace > first_brace:
        candidate = cleaned[first_brace : last_brace + 1]
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass

    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


class BaseAIProvider(ABC):
    """Common interface for Gemini, OpenAI, and Anthropic adapters."""

    name: str = "base"

    @abstractmethod
    def is_configured(self) -> bool:
        """Return True if an API key is configured for this provider."""

    @abstractmethod
    def get_selected_model(self) -> str:
        """Return the active model name."""

    @abstractmethod
    async def list_available_models(self, timeout: float = 10.0) -> List[str]:
        """Fetch currently available model names from the provider."""

    async def check_model_availability(self, timeout: float = 10.0) -> Dict[str, Any]:
        """Validate the configured model against live available models and select a safe fallback if needed."""
        configured_model = self.get_selected_model()
        if not self.is_configured():
            return {
                "provider": self.name,
                "configured": False,
                "selected_model": configured_model,
                "model_verified": False,
                "available_models_count": 0,
                "note": "API key not configured",
            }

        try:
            available = await self.list_available_models(timeout=timeout)
            if not available:
                return {
                    "provider": self.name,
                    "configured": True,
                    "selected_model": configured_model,
                    "model_verified": False,
                    "available_models_count": 0,
                    "note": "Could not retrieve model catalog; using configured model",
                }

            if configured_model in available:
                return {
                    "provider": self.name,
                    "configured": True,
                    "selected_model": configured_model,
                    "model_verified": True,
                    "available_models_count": len(available),
                    "note": f"Verified model '{configured_model}' is available",
                }

            fallback_model = self._pick_fallback_model(available)
            return {
                "provider": self.name,
                "configured": True,
                "selected_model": fallback_model,
                "configured_model": configured_model,
                "model_verified": True,
                "available_models_count": len(available),
                "note": f"Configured model '{configured_model}' not found; selected verified model '{fallback_model}'",
            }
        except Exception as exc:
            logger.warning("Model availability check failed for %s: %s", self.name, sanitize_error_text(str(exc)))
            return {
                "provider": self.name,
                "configured": True,
                "selected_model": configured_model,
                "model_verified": False,
                "available_models_count": 0,
                "note": f"Model verification skipped: {sanitize_error_text(str(exc))[:120]}",
            }

    def _pick_fallback_model(self, available: List[str]) -> str:
        """Choose the best available model when the configured default is unavailable."""
        return available[0] if available else self.get_selected_model()

    @abstractmethod
    async def _raw_request(
        self,
        prompt: str,
        system_prompt: str,
        model: str,
        timeout: float,
    ) -> str:
        """Perform one provider API call and return raw text response."""

    async def generate_json(
        self,
        prompt: str,
        system_prompt: str,
        schema_model: Optional[Type[BaseModel]] = None,
        timeout: float = 60.0,
        max_retries: int = 3,
    ) -> Dict[str, Any]:
        """
        Execute structured JSON generation with model verification, retries with exponential backoff,
        timeout protection, malformed JSON recovery, and optional Pydantic validation.
        """
        if not self.is_configured():
            raise ProviderError(f"{self.name} API key is missing.", error_type="missing_key")

        model_info = await self.check_model_availability(timeout=min(10.0, timeout))
        model = model_info.get("selected_model") or self.get_selected_model()

        last_error: Optional[ProviderError] = None
        current_prompt = prompt

        for attempt in range(max_retries):
            try:
                raw_text = await self._raw_request(
                    prompt=current_prompt,
                    system_prompt=system_prompt,
                    model=model,
                    timeout=timeout,
                )
                parsed = extract_json_from_text(raw_text)
                if parsed is None:
                    last_error = ProviderError(
                        f"{self.name} returned malformed JSON.",
                        error_type="invalid_json",
                        retryable=True,
                    )
                    current_prompt = (
                        prompt
                        + "\n\nCRITICAL: Your previous response was not valid JSON. "
                        "Return ONLY a single valid JSON object matching the schema."
                    )
                elif schema_model is not None:
                    try:
                        validated = schema_model.model_validate(parsed)
                        return validated.model_dump()
                    except ValidationError as ve:
                        last_error = ProviderError(
                            f"{self.name} response failed schema validation: {ve.errors()[0].get('msg', 'invalid schema')}",
                            error_type="validation_error",
                            retryable=True,
                        )
                        current_prompt = (
                            prompt
                            + "\n\nCRITICAL: Ensure all fields, types, and numeric start/end timestamps strictly match the JSON schema."
                        )
                else:
                    return parsed

            except ProviderError as pe:
                last_error = pe
                if not pe.retryable:
                    raise
            except httpx.TimeoutException:
                last_error = ProviderError(
                    f"{self.name} request timed out after {timeout:.0f}s.",
                    error_type="timeout",
                    retryable=True,
                )
            except httpx.RequestError as re_err:
                last_error = ProviderError(
                    f"{self.name} network error: {sanitize_error_text(str(re_err))}",
                    error_type="network_error",
                    retryable=True,
                )
            except Exception as exc:
                last_error = ProviderError(
                    f"{self.name} unexpected error: {sanitize_error_text(str(exc))}",
                    error_type="api_error",
                    retryable=False,
                )
                raise last_error

            if attempt < max_retries - 1:
                if (
                    self.name == "gemini"
                    and last_error is not None
                    and last_error.error_type in {"timeout", "server_error", "rate_limit"}
                    and model != "gemini-3.5-flash-lite"
                ):
                    logger.warning(
                        "Gemini model '%s' hit %s; switching retry to fast 'gemini-3.5-flash-lite'.",
                        model,
                        last_error.error_type,
                    )
                    model = "gemini-3.5-flash-lite"
                delay = (1.0 * (2 ** attempt)) + random.uniform(0.0, 0.3)
                logger.warning(
                    "%s attempt %d/%d failed (%s). Retrying in %.2fs...",
                    self.name,
                    attempt + 1,
                    max_retries,
                    last_error.error_type if last_error else "unknown",
                    delay,
                )
                await asyncio.sleep(delay)

        raise last_error or ProviderError(f"{self.name} failed after {max_retries} attempts.")
