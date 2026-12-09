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


def call_provider(
    *,
    provider: str,
    model: str,
    base_url: str,
    api_key: str,
    messages: list[dict],
    max_tokens: int,
    timeout: int = 60,
    fallback_model: str = "",
) -> ModelResult:
    """One real provider call. Fallback uses the same provider and key, not a second vendor."""

    from aifarm.models.providers import build_litellm_kwargs

    import litellm

    try:
        kwargs = build_litellm_kwargs(provider=provider, model=model, base_url=base_url, api_key=api_key)
        return _from_response(litellm.completion(messages=messages, max_tokens=max_tokens, timeout=timeout, **kwargs), model)
    except Exception:
        if not fallback_model or fallback_model == model:
            raise
        kwargs = build_litellm_kwargs(provider=provider, model=fallback_model, base_url=base_url, api_key=api_key)
        return _from_response(
            litellm.completion(messages=messages, max_tokens=max_tokens, timeout=timeout, **kwargs),
            fallback_model,
        )


def stream_provider(
    *,
    provider: str,
    model: str,
    base_url: str,
    api_key: str,
    messages: list[dict],
    max_tokens: int,
    timeout: int = 60,
):
    """Yield text fragments, then one ModelResult. No artificial delay. No fallback mid-stream."""

    from aifarm.models.providers import build_litellm_kwargs

    import litellm

    kwargs = build_litellm_kwargs(provider=provider, model=model, base_url=base_url, api_key=api_key)
    chunks = litellm.completion(messages=messages, max_tokens=max_tokens, timeout=timeout, stream=True, **kwargs)
    parts: list[str] = []
    last = None
    for chunk in chunks:
        last = chunk
        choices = getattr(chunk, "choices", None) or []
        if not choices:
            continue
        delta = getattr(choices[0], "delta", None)
        text = getattr(delta, "content", None) or ""
        if text:
            parts.append(text)
            yield text
    yield _from_response(last, model, text="".join(parts)) if last is not None else ModelResult(
        text="".join(parts), prompt_tokens=0, completion_tokens=0, model=model, cost_micro=None
    )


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
    return _from_response(response, model, text=text)


def _from_response(response, model: str, text: str | None = None) -> ModelResult:
    if text is None:
        choices = getattr(response, "choices", None) or []
        message = getattr(choices[0], "message", None) if choices else None
        text = getattr(message, "content", None) or ""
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
