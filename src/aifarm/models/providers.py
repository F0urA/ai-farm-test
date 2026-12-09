"""Providers the gateway can actually call through LiteLLM.

Each entry uses an official API, not a chat subscription. A missing key is not
replaced with a guessed one.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ProviderSpec:
    id: str
    label: str
    default_base_url: str
    key_required: bool
    note: str
    # "openai" sends openai/{model} plus api_base. "anthropic" uses LiteLLM's native prefix.
    wire: str


PROVIDERS: dict[str, ProviderSpec] = {
    item.id: item
    for item in (
        ProviderSpec(
            "chatgpt",
            "ChatGPT subscription",
            "https://api.openai.com/v1",
            False,
            "Sign in with ChatGPT. Plus or Pro plan usage, via OpenAI OAuth. Not a pasted API key and not a browser cookie.",
            "chatgpt",
        ),
        ProviderSpec(
            "openai",
            "OpenAI API key",
            "https://api.openai.com/v1",
            True,
            "API key from the OpenAI platform. A ChatGPT subscription is not this key.",
            "openai",
        ),
        ProviderSpec(
            "anthropic",
            "Anthropic",
            "",
            True,
            "API key from the Anthropic console. A Claude.ai subscription is not a key.",
            "anthropic",
        ),
        ProviderSpec(
            "gemini",
            "Google Gemini",
            "https://generativelanguage.googleapis.com/v1beta/openai/",
            True,
            "API key from Google AI Studio. The call uses Google's OpenAI-compatible endpoint.",
            "openai",
        ),
        ProviderSpec(
            "xai",
            "xAI / Grok",
            "https://api.x.ai/v1",
            True,
            "API key from the xAI console. A Grok chat subscription is not a key.",
            "openai",
        ),
        ProviderSpec(
            "deepseek",
            "DeepSeek",
            "https://api.deepseek.com/v1",
            True,
            "API key from the DeepSeek platform.",
            "openai",
        ),
        ProviderSpec(
            "zai",
            "Z.ai / GLM",
            "https://api.z.ai/api/paas/v4",
            True,
            "General API key from the Z.ai console. The coding-plan endpoint is not used.",
            "openai",
        ),
        ProviderSpec(
            "openrouter",
            "OpenRouter",
            "https://openrouter.ai/api/v1",
            True,
            "API key from OpenRouter.",
            "openai",
        ),
        ProviderSpec(
            "ollama",
            "Ollama",
            "http://127.0.0.1:11434/v1",
            False,
            "Local OpenAI-compatible server. A key is optional.",
            "openai",
        ),
        ProviderSpec(
            "custom",
            "Custom OpenAI-compatible API",
            "",
            True,
            "You supply the base URL. The farm does not guess a vendor.",
            "openai",
        ),
    )
}


def public_providers() -> list[dict]:
    return [
        {
            "id": spec.id,
            "label": spec.label,
            "default_base_url": spec.default_base_url,
            "key_required": spec.key_required,
            "note": spec.note,
        }
        for spec in PROVIDERS.values()
    ]


def build_litellm_kwargs(*, provider: str, model: str, base_url: str, api_key: str) -> dict:
    spec = PROVIDERS.get(provider)
    if spec is None:
        raise ValueError(f"unknown provider {provider}")
    if spec.wire == "chatgpt":
        raise ValueError("ChatGPT plan usage does not use an API key")
    name = model.strip()
    if not name:
        raise ValueError("model name is empty")
    if spec.wire == "anthropic":
        if not api_key:
            raise ValueError("Anthropic requires an API key")
        return {"model": f"anthropic/{name}", "api_key": api_key}
    url = (base_url or spec.default_base_url).strip()
    if not url:
        raise ValueError(f"{spec.label} requires a base URL")
    if spec.key_required and not api_key:
        raise ValueError(f"{spec.label} requires an API key")
    return {"model": f"openai/{name}", "api_base": url.rstrip("/"), "api_key": api_key or "not-required"}
