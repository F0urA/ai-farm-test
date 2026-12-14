"""Operator chat with one agent. The reply is text. This path does not call tools."""

from __future__ import annotations

from uuid import UUID, uuid4

from aifarm.domain.errors import Conflict, FarmError, NotFound

MAX_TITLE = 120
MAX_CONTENT = 8_000
HISTORY_LIMIT = 40


class ReplyFailed(Exception):
    """The user line is stored. The model call did not produce a reply."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class ConversationManager:
    def __init__(self, store, resolve_call, complete) -> None:
        self.store = store
        self.resolve_call = resolve_call
        self.complete = complete

    def create(self, agent_id: UUID, title: str = "") -> dict:
        self._agent(agent_id)
        saved = self.store.insert_conversation(uuid4(), agent_id, _title(title))
        self.store.audit("operator", "conversation.create", "conversation", str(saved["id"]), {})
        return saved

    def update(self, conversation_id: UUID, *, title: str | None = None, pinned: bool | None = None) -> dict:
        if title is None and pinned is None:
            current = self.store.get_conversation(conversation_id)
            if current is None:
                raise NotFound(str(conversation_id))
            return current
        saved = self.store.save_conversation(
            conversation_id,
            title=None if title is None else _title(title),
            pinned=pinned,
        )
        self.store.audit("operator", "conversation.update", "conversation", str(saved["id"]), {})
        return saved

    def delete(self, conversation_id: UUID) -> None:
        self.store.delete_conversation(conversation_id)
        self.store.audit("operator", "conversation.delete", "conversation", str(conversation_id), {})

    def send(self, conversation_id: UUID, content: str) -> dict:
        text = _content(content)
        conversation = self.store.get_conversation(conversation_id)
        if conversation is None:
            raise NotFound(str(conversation_id))
        agent = self._agent(conversation["agent_id"])
        call = self.resolve_call(agent)
        if not call:
            raise Conflict("Модель диалога не настроена. Сообщение не сохранено.")
        self.store.insert_message(conversation_id, role="user", content=text)
        if not conversation["title"]:
            self.store.save_conversation(conversation_id, title=_title(_headline(text)))
        history = self.store.list_messages(conversation_id)[-HISTORY_LIMIT:]
        messages = [{"role": "system", "content": _instructions(agent, self.store)}]
        messages.extend({"role": item["role"], "content": item["content"]} for item in history)
        cap = int(getattr(agent, "per_call_token_cap", 1024) or 1024)
        timeout = int(getattr(agent, "timeout_seconds", 60) or 60)
        try:
            result = self.complete(
                call,
                messages,
                max_tokens=min(max(cap, 16), 4096),
                timeout=min(max(timeout, 10), 120),
            )
        except Exception as exc:
            raise ReplyFailed(_redact(str(exc), call)) from exc
        reply = self.store.insert_message(
            conversation_id,
            role="assistant",
            content=str(getattr(result, "text", "") or ""),
            model=str(getattr(result, "model", "") or call.get("model") or ""),
            prompt_tokens=int(getattr(result, "prompt_tokens", 0) or 0),
            completion_tokens=int(getattr(result, "completion_tokens", 0) or 0),
        )
        self.store.add_usage(
            agent_id=agent.id,
            task_id=None,
            model=reply["model"] or str(call.get("model") or ""),
            prompt_tokens=reply["prompt_tokens"],
            completion_tokens=reply["completion_tokens"],
            cost_micro=getattr(result, "cost_micro", None),
            source="dialogue",
        )
        self.store.audit("operator", "conversation.send", "conversation", str(conversation_id), {})
        saved = self.store.get_conversation(conversation_id)
        return {"conversation": saved, "message": reply}

    def _agent(self, agent_id: UUID):
        agent = self.store.get_agent(agent_id)
        if agent is None or agent.deleted_at is not None:
            raise NotFound(str(agent_id))
        return agent


def _instructions(agent, store) -> str:
    from aifarm.runtime.runner import system_content

    prompt = system_content(agent.system_prompt or "", store.skill_bodies_for_agent(agent.id))
    note = (
        "Это чат оператора с этим агентом. Отвечай по-русски и по делу. "
        "Инструменты рабочего дерева, shell и MCP в этом чате не вызываются. "
        "Не выдумывай запуски инструментов и результаты, которых нет в переписке."
    )
    return f"{prompt}\n\n{note}" if prompt else note


def _title(value) -> str:
    text = " ".join(str(value or "").split())
    if len(text) > MAX_TITLE:
        raise FarmError("Название слишком длинное.")
    return text


def _content(value) -> str:
    text = str(value or "").strip()
    if not text:
        raise FarmError("Введите сообщение.")
    if len(text) > MAX_CONTENT:
        raise FarmError("Сообщение слишком длинное.")
    return text


def _headline(text: str) -> str:
    line = text.splitlines()[0].strip()
    if len(line) <= MAX_TITLE:
        return line
    return line[: MAX_TITLE - 1].rstrip() + "…"


def _redact(text: str, call: dict) -> str:
    secret = str(call.get("api_key") or "")
    oauth = call.get("oauth") or {}
    for hidden in (secret, str(oauth.get("access_token") or ""), str(oauth.get("refresh_token") or "")):
        if hidden:
            text = text.replace(hidden, "***")
    return text[:300]
