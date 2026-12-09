# Терминальный клиент

Клиент `aifarm` говорит с уже запущенным API. Он не открывает PostgreSQL и не останавливает worker, когда вы его закрываете.

## Установка

Из корня репозитория, Python 3.12:

```bash
python -m venv .venv
.venv/bin/pip install -e .
.venv/bin/aifarm --help
.venv/bin/aifarm --version
```

Сервер по-прежнему запускается так:

```bash
python -m aifarm api
python -m aifarm worker
```

или `docker compose up --build`.

## Первое подключение

В интерактивном терминале:

```bash
aifarm connect
```

Мастер спрашивает URL, токен (ввод скрыт и не пишется в историю), имя подключения, язык, тему и необязательную модель диалога. Затем вызывается проверка `/doctor`.

Без терминала:

```bash
aifarm connect lab --url http://127.0.0.1:8080 --token "$FARM_API_TOKEN"
```

Токен кладётся в системный keyring, если модуль `keyring` установлен и работает. Иначе — в `~/.config/aifarm/credentials.json` с правами `0600`. Повторный запуск мастер не показывает.

Переменные `AIFARM_URL` и `AIFARM_TOKEN` перекрывают сохранённое подключение. Несколько имён живут рядом: `aifarm connect lab` делает его активным.

Каталог можно переопределить: `AIFARM_CONFIG_DIR`.

## Запуск

```bash
aifarm
aifarm chat
aifarm chat --resume SESSION_ID
aifarm status
aifarm agents list
aifarm tasks list
aifarm profiles list
aifarm doctor
aifarm config
aifarm monitor
```

`aifarm` открывает REPL. `aifarm monitor` только рисует таблицы раз в три секунды. Ctrl+C в обоих случаях не включает kill switch.

Стартовый экран и таблицы ниже сняты с этого клиента против реального API (агент включён командой `/enable`, задача создана API, worker отметил heartbeat). Цвет в PNG не передавался: это текст, который напечатал Rich.

![Стартовый экран](../images/cli-start.png)

![Агенты и задачи](../images/cli-agents.png)

## Клавиши

- Enter отправляет строку.
- Alt+Enter вставляет перевод строки.
- Tab дополняет команды и имена из последнего кэша. Сеть во время Tab не вызывается.
- Стрелки вверх и вниз и Ctrl+R ходят по истории `~/.config/aifarm/history`.
- Ctrl+C отменяет текущий ввод.
- Ctrl+D закрывает клиент.
- Глобальная остановка только `/stop` и только после ввода слова `stop`.

## Диалог

Обычный текст, не начинающийся с `/`, уходит в `POST /api/v1/consult`. Сервер отвечает одним целым сообщением. Потока нет, и клиент его не имитирует. Если модель не настроена, будет ошибка, а не выдуманный ответ. Текст ответа не выполняется как команда.

## Ограничения

- Один `LLM_BASE_URL` на сервере. Отдельного реестра провайдеров нет: `/providers` прямо говорит, что команды нет.
- `/restart` и `/logs` тоже недоступны: у API нет таких операций.
- SSE нет. `/events` читает уже записанный аудит.
- Пока нет RBAC, не выставляйте API в публичный интернет.
- `aifarm monitor` не использует Textual.
