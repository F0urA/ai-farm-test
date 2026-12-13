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

## Диалог с 0.4.0

`/model` сохраняет провайдер диалога на сервере. Ключ пишется в `model-secrets.json` с правами `0600` и не возвращается API. Модели агентов этой командой не меняются. Их по-прежнему меняет `PATCH` или `/model agent`.

Подключены каталогом, через LiteLLM, без отдельного прокси: OpenAI, Anthropic, Gemini, xAI, DeepSeek, Z.ai, OpenRouter, Mistral, Groq, Together, Fireworks, Cerebras, Moonshot, NVIDIA, DeepInfra, Hugging Face, Poe, Synthetic, NanoGPT, Featherless, Chutes, Ollama Cloud, Inception, Venice, локальный Ollama и произвольный OpenAI-совместимый URL. Anthropic идёт родным префиксом `anthropic/`. Остальные — `openai/<модель>` и официальный `api_base`. Адрес из каталога нельзя подменить.

Подписка и ключ — разные входы. ChatGPT тратит план Plus или Pro через официальный OAuth. Grok тратит подписку Grok или X через device-code на `auth.x.ai`; ключ console.x.ai остаётся провайдером `xai`. OpenRouter и Poe могут выпустить ключ входа в браузере, и этот ключ списывается с того аккаунта. Секрет не возвращается API.

Проверка — один короткий запрос «pong». Пока ключа нет, она не выполнялась. `test_live_provider_when_configured` по-прежнему пропускается.

`/consult` отдаёт поток SSE, если клиент просит `stream: true`. Искусственной задержки нет. Обрыв ожидания в CLI не включает kill switch и не гарантирует отмену уже ушедшего HTTP-запроса.

Расход диалога пишется в `budget_ledger` с `source=dialogue` и не смешивается с задачами. Неизвестная цена остаётся `null`.
