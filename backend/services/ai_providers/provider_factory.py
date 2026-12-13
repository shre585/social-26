from typing import Any, Dict, Optional
from backend.config import settings
from backend.services.ai_providers.base_provider import BaseAIProvider
from backend.services.ai_providers.gemini_provider import GeminiProvider
from backend.services.ai_providers.openai_provider import OpenAIProvider
from backend.services.ai_providers.anthropic_provider import AnthropicProvider

_PROVIDERS: Dict[str, BaseAIProvider] = {
    "gemini": GeminiProvider(),
    "openai": OpenAIProvider(),
    "anthropic": AnthropicProvider(),
}


def get_ai_provider(provider_name: Optional[str] = None) -> Optional[BaseAIProvider]:
    """Return the active AI provider adapter, or None if in mock/heuristic mode."""
    target = (provider_name or settings.active_llm_provider or "mock").strip().lower()
    if target == "mock":
        return None
    provider = _PROVIDERS.get(target)
    if provider and provider.is_configured():
        return provider
    return None


async def get_ai_status(verify_live: bool = False) -> Dict[str, Any]:
    """
    Return provider availability and AI configuration status without exposing API keys.
    """
    active = settings.active_llm_provider
    providers_status: Dict[str, Any] = {}

    for key, adapter in _PROVIDERS.items():
        configured = adapter.is_configured()
        selected_model = adapter.get_selected_model()
        info: Dict[str, Any] = {
            "configured": configured,
            "selected_model": selected_model,
            "model_verified": False,
            "available_models_count": 0,
            "note": "Not configured" if not configured else "Configured",
        }
        if configured and verify_live:
            checked = await adapter.check_model_availability(timeout=8.0)
            info.update({
                "selected_model": checked.get("selected_model", selected_model),
                "model_verified": checked.get("model_verified", False),
                "available_models_count": checked.get("available_models_count", 0),
                "note": checked.get("note", "Configured"),
            })
        providers_status[key] = info

    active_info = providers_status.get(active, {})
    return {
        "ai_enabled": settings.is_ai_enabled,
        "active_provider": active,
        "active_model": active_info.get("selected_model") if active != "mock" else None,
        "model_verified": active_info.get("model_verified", False),
        "mode": "ai" if settings.is_ai_enabled else "heuristic_fallback",
        "warning": (
            None
            if settings.is_ai_enabled
            else "No AI API key configured. Running in clearly labeled local heuristic fallback mode."
        ),
        "providers": providers_status,
    }
