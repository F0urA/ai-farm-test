# Провайдеры моделей

Ферма не привязана к имени модели в коде. Имя приходит из карточки агента или из `LLM_MODEL` при первичном посеве.

## Реализовано

`LiteLLMGateway` вызывает `litellm.completion` с моделью `openai/<имя>`, `api_base=LLM_BASE_URL`, `api_key=LLM_API_KEY`. Это любой сервер с `POST /v1/chat/completions`. Подписка на чат таким ключом не является.

Если вызов упал и у агента задана `fallback_model`, шлюз повторяет его один раз с запасным именем и тем же base URL.

Нет `LLM_BASE_URL` — worker ставит `MissingModel`. Вызов падает с явной ошибкой. Ответ не выдумывается.

Лимит проверяется до вызова: остаток токенов агента, задачи и, если задан, фермы. `per_call_token_cap` режет один запрос. Факт пишется в `budget_ledger`. Смена модели — `PATCH /api/v1/agents/{id}` с полем `model`. Следующий вызов читает строку заново, процесс не перезапускается. Это `test_model_change_is_visible_without_a_new_process`.

## Что проверялось

2026-12-08, LiteLLM 1.112.3:

- Локальный HTTP-сервер с телом chat completion. `test_litellm_gateway_against_a_local_openai_compatible_server` получил `pong` и usage `3/1`. Это проверка протокола, не провайдера.
- `test_live_provider_when_configured` пропущен: `LLM_BASE_URL` не задан.

Предупреждение LiteLLM: `DeprecationWarning: There is no current event loop` в `_service_logger.py`. На результат теста не повлияло.

## Не подключено

Отдельные адаптеры Anthropic, Gemini, xAI, DeepSeek, Qwen, Ollama, OpenRouter сверх того, что уже умеет OpenAI-совместимый URL или сам LiteLLM при другой схеме имени. Прокси LiteLLM не поднимается. Имена вроде `anthropic/...` в этой поставке не конфигурируются YAML-ом шлюза: базовый URL один.
