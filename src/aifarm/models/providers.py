"""Providers the gateway can call.

`auth=api` is an official API key. `auth=subscription` spends the operator's
own plan through that vendor's sign-in. `auth=account` spends that account's
credits, either with a key or with the vendor's browser sign-in. A chat plan
is never treated as an API key, and a missing key is not invented.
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
    # "chatgpt" is the ChatGPT plan flow and does not go through LiteLLM.
    wire: str
    # api | subscription | account
    auth: str = "api"
    # Empty, or the sign-in flow id: chatgpt, grok, openrouter, poe.
    sign_in: str = ""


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
            "subscription",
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
            "xAI API",
            "https://api.x.ai/v1",
            True,
            "API key from console.x.ai. A Grok or X subscription is not this key.",
            "openai",
        ),
        ProviderSpec(
            "grok",
            "Grok subscription",
            "https://cli-chat-proxy.grok.com/v1",
            True,
            "Sign in with an existing Grok or X subscription. Device login at auth.x.ai. Not an API key, and not a browser cookie.",
            "openai",
            "subscription",
            "grok",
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
            "API key, or browser sign-in that issues a key billed to that OpenRouter account.",
            "openai",
            "account",
            "openrouter",
        ),
        ProviderSpec(
            "mistral",
            "Mistral",
            "https://api.mistral.ai/v1",
            True,
            "API key from the Mistral console. A Le Chat subscription is not this key.",
            "openai",
        ),
        ProviderSpec(
            "groq",
            "Groq",
            "https://api.groq.com/openai/v1",
            True,
            "API key from the Groq console.",
            "openai",
        ),
        ProviderSpec(
            "together",
            "Together AI",
            "https://api.together.ai/v1",
            True,
            "API key from Together AI.",
            "openai",
        ),
        ProviderSpec(
            "fireworks",
            "Fireworks AI",
            "https://api.fireworks.ai/inference/v1",
            True,
            "API key from Fireworks AI.",
            "openai",
        ),
        ProviderSpec(
            "cerebras",
            "Cerebras",
            "https://api.cerebras.ai/v1",
            True,
            "API key from Cerebras.",
            "openai",
        ),
        ProviderSpec(
            "moonshot",
            "Moonshot AI (Kimi)",
            "https://api.moonshot.ai/v1",
            True,
            "API key from the Moonshot console. A Kimi chat subscription is not this key.",
            "openai",
        ),
        ProviderSpec(
            "nvidia",
            "NVIDIA",
            "https://integrate.api.nvidia.com/v1",
            True,
            "API key from NVIDIA NIM.",
            "openai",
        ),
        ProviderSpec(
            "deepinfra",
            "DeepInfra",
            "https://api.deepinfra.com/v1/openai",
            True,
            "API key from DeepInfra.",
            "openai",
        ),
        ProviderSpec(
            "huggingface",
            "Hugging Face",
            "https://router.huggingface.co/v1",
            True,
            "Access token from Hugging Face. Usage draws on that account's credits.",
            "openai",
            "account",
        ),
        ProviderSpec(
            "poe",
            "Poe",
            "https://api.poe.com/v1",
            True,
            "API key from Poe. Browser sign-in is available when AIFARM_POE_CLIENT_ID is set. Points come from that Poe account.",
            "openai",
            "account",
            "poe",
        ),
        ProviderSpec(
            "synthetic",
            "Synthetic",
            "https://api.synthetic.new/openai/v1",
            True,
            "API key from Synthetic. Quota follows that account.",
            "openai",
        ),
        ProviderSpec(
            "nanogpt",
            "NanoGPT",
            "https://api.nano-gpt.com/api/v1",
            True,
            "API key from NanoGPT.",
            "openai",
        ),
        ProviderSpec(
            "featherless",
            "Featherless",
            "https://api.featherless.ai/v1",
            True,
            "API key from Featherless.",
            "openai",
        ),
        ProviderSpec(
            "chutes",
            "Chutes",
            "https://llm.chutes.ai/v1",
            True,
            "API key from Chutes. Limits follow that account and the selected model.",
            "openai",
        ),
        ProviderSpec(
            "ollama-cloud",
            "Ollama Cloud",
            "https://ollama.com/v1",
            True,
            "API key from Ollama Cloud. This is not the local Ollama server.",
            "openai",
        ),
        ProviderSpec(
            "inception",
            "Inception",
            "https://api.inceptionlabs.ai/v1",
            True,
            "API key from Inception.",
            "openai",
        ),
        ProviderSpec(
            "venice",
            "Venice",
            "https://api.venice.ai/api/v1",
            True,
            "API key from Venice.",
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
            "auth": spec.auth,
            "sign_in": spec.sign_in,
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
