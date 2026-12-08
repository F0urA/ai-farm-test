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

## Not wired

No separate adapters for Anthropic, Gemini, xAI, DeepSeek, Qwen, Ollama, or OpenRouter beyond an OpenAI-compatible URL, or beyond whatever LiteLLM would do with a different model prefix. The LiteLLM proxy is not deployed. Names such as `anthropic/...` are not configured in this version: there is one base URL.
