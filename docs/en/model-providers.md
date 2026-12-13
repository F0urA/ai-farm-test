# Model providers

The farm does not hard-code a model name. The name comes from the agent row, or from `LLM_MODEL` when templates are seeded.

## Implemented

`LiteLLMGateway` calls `litellm.completion` with model `openai/<name>`, `api_base=LLM_BASE_URL`, and `api_key=LLM_API_KEY`. That is any server that accepts `POST /v1/chat/completions`. A chat subscription is not this key.

If the call fails and the agent has `fallback_model`, the gateway tries once more with that name and the same base URL.

With no `LLM_BASE_URL`, the worker installs `MissingModel`. The call fails with an explicit error. No answer is invented.

The limit is checked before the call: remaining tokens for the agent, the task, and the farm when `farm_token_limit` is set. `per_call_token_cap` bounds one request. Actual use is stored in `budget_ledger`. Changing the model is `PATCH /api/v1/agents/{id}` with `model`. The next call reads the row again. The process is not restarted. Covered by `test_model_change_is_visible_without_a_new_process`.

## What was run

2026-12-08, LiteLLM 1.112.3:

- A local HTTP server returned a chat completion. `test_litellm_gateway_against_a_local_openai_compatible_server` observed `pong` and usage `3/1`. That checks the protocol, not a provider.
- `test_live_provider_when_configured` was skipped: `LLM_BASE_URL` was unset.

LiteLLM warning: `DeprecationWarning: There is no current event loop` in `_service_logger.py`. It did not change the test result.

## Dialogue since 0.4.0

`/model` stores the dialogue provider on the server. The key is written to `model-secrets.json` with mode `0600` and is not returned by the API. That command does not change agent models. Those still change through `PATCH` or `/model agent`.

The catalog, via LiteLLM and without a separate proxy: OpenAI, Anthropic, Gemini, xAI, DeepSeek, Z.ai, OpenRouter, Mistral, Groq, Together, Fireworks, Cerebras, Moonshot, NVIDIA, DeepInfra, Hugging Face, Poe, Synthetic, NanoGPT, Featherless, Chutes, Ollama Cloud, Inception, Venice, local Ollama, and a custom OpenAI-compatible URL. Anthropic uses the native `anthropic/` prefix. The others use `openai/<model>` and the vendor's documented `api_base`. A catalog base URL cannot be replaced.

A subscription and an API key are different sign-ins. ChatGPT spends a Plus or Pro plan through the official OAuth flow. Grok spends a Grok or X subscription through the device-code flow at `auth.x.ai`; a console.x.ai key stays the `xai` provider. OpenRouter and Poe can issue a key from browser sign-in, and that key is billed to that account. The secret is not returned by the API.

The check is one short "pong" call. It was not run: there is no key. `test_live_provider_when_configured` is still skipped.

`/consult` returns an SSE stream when the client sends `stream: true`. There is no artificial delay. Cancelling the wait in the CLI does not turn on the kill switch and does not guarantee that the HTTP request already sent is aborted.

Dialogue spend is stored in `budget_ledger` with `source=dialogue`, separate from tasks. An unknown price stays `null`.
