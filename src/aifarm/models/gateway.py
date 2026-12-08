"""Model calls go through this gateway. Names are not hard-coded to one vendor.

LiteLLM talks to an OpenAI-compatible base URL. A chat subscription is not used.
An in-flight HTTP request cannot be cancelled by the farm; the timeout is the bound.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ModelResult:
    text: str
    prompt_tokens: int
    completion_tokens: int
    model: str
    # None: the provider did not say what the call cost. Callers must not store that as zero.
    cost_micro: int | None = None


class ModelClient:
    def complete(
        self,
        *,
        model: str,
        messages: list[dict],
        max_tokens: int,
        fallback_model: str | None = None,
        timeout: int = 60,
    ) -> ModelResult:
        raise NotImplementedError


@dataclass
class ScriptedModel(ModelClient):
    """Test double. Not a live provider."""

    responses: list[str]
    on_call: object | None = None
    calls: list[str] = field(default_factory=list)

    def complete(self, *, model: str, messages: list[dict], max_tokens: int, fallback_model: str | None = None, timeout: int = 60) -> ModelResult:
        self.calls.append(model)
        if self.on_call is not None:
            self.on_call(model)
        if not self.responses:
            raise RuntimeError("scripted model has no response left")
        text = self.responses.pop(0)
        return ModelResult(text=text, prompt_tokens=5, completion_tokens=5, model=model)


class LiteLLMGateway(ModelClient):
    def __init__(self, base_url: str, api_key: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key

    def complete(
        self,
        *,
        model: str,
        messages: list[dict],
        max_tokens: int,
        fallback_model: str | None = None,
        timeout: int = 60,
    ) -> ModelResult:
        import litellm

        try:
            return _call(litellm, model, messages, max_tokens, timeout, self.base_url, self.api_key)
        except Exception:
            if not fallback_model or fallback_model == model:
                raise
            return _call(litellm, fallback_model, messages, max_tokens, timeout, self.base_url, self.api_key)


class MissingModel(ModelClient):
    def complete(self, *, model: str, messages: list[dict], max_tokens: int, fallback_model: str | None = None, timeout: int = 60) -> ModelResult:
        raise RuntimeError("LLM_BASE_URL is not set. Refusing to pretend a provider answered.")


def _call(litellm, model: str, messages, max_tokens: int, timeout: int, base_url: str, api_key: str) -> ModelResult:
    response = litellm.completion(
        model=f"openai/{model}",
        messages=messages,
        max_tokens=max_tokens,
        timeout=timeout,
        api_base=base_url,
        api_key=api_key or "missing",
    )
    text = response.choices[0].message.content or ""
    usage = getattr(response, "usage", None)
    prompt = int(getattr(usage, "prompt_tokens", 0) or 0)
    completion = int(getattr(usage, "completion_tokens", 0) or 0)
    hidden = getattr(response, "_hidden_params", None) or {}
    raw_cost = hidden.get("response_cost") if isinstance(hidden, dict) else None
    cost_micro = None
    if raw_cost is not None:
        cost_micro = int(round(float(raw_cost) * 1_000_000))
    return ModelResult(
        text=text,
        prompt_tokens=prompt,
        completion_tokens=completion,
        model=model,
        cost_micro=cost_micro,
    )
