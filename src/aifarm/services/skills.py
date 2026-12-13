"""Skill text is extra instruction for a model. It is not a script and it adds no tool."""

from __future__ import annotations

from uuid import UUID, uuid4

from aifarm.domain.errors import FarmError, NotFound
from aifarm.domain.schemas import Skill
from aifarm.storage.store import FarmStore

MAX_NAME = 80
MAX_DESCRIPTION = 400
MAX_BODY = 16_000


class SkillManager:
    def __init__(self, store: FarmStore) -> None:
        self.store = store

    def create(self, fields: dict) -> Skill:
        skill = Skill(
            id=uuid4(),
            name=_name(fields.get("name")),
            description=_description(fields.get("description", "")),
            body=_body(fields.get("body", "")),
        )
        saved = self.store.insert_skill(skill)
        self.store.audit("operator", "skill.create", "skill", str(saved.id), {"name": saved.name})
        return saved

    def update(self, skill_id: UUID, fields: dict) -> Skill:
        current = self.store.get_skill(skill_id)
        if current is None:
            raise NotFound(str(skill_id))
        data = current.model_dump()
        if "name" in fields:
            data["name"] = _name(fields["name"])
        if "description" in fields:
            data["description"] = _description(fields["description"])
        if "body" in fields:
            data["body"] = _body(fields["body"])
        saved = self.store.save_skill(Skill.model_validate(data))
        self.store.audit("operator", "skill.update", "skill", str(saved.id), {"fields": sorted(fields)})
        return saved

    def delete(self, skill_id: UUID) -> None:
        self.store.delete_skill(skill_id)
        self.store.audit("operator", "skill.delete", "skill", str(skill_id), {})

    def bind(self, skill_id: UUID, agent_ids: list[UUID]) -> Skill:
        saved = self.store.set_skill_agents(skill_id, agent_ids)
        self.store.audit(
            "operator",
            "skill.bind",
            "skill",
            str(saved.id),
            {"agents": [str(item) for item in saved.agent_ids]},
        )
        return saved


def _name(value) -> str:
    text = str(value or "").strip()
    if not text or len(text) > MAX_NAME or any(char in text for char in "\r\n\t"):
        raise FarmError(f"skill name must be 1..{MAX_NAME} characters without line breaks")
    return text


def _description(value) -> str:
    text = str(value or "").strip()
    if len(text) > MAX_DESCRIPTION:
        raise FarmError(f"skill description is longer than {MAX_DESCRIPTION} characters")
    return text


def _body(value) -> str:
    text = str(value or "")
    if len(text) > MAX_BODY:
        raise FarmError(f"skill text is longer than {MAX_BODY} characters")
    return text
