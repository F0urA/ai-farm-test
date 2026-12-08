"""Parse one model message into a structured action. Prose is not a command."""

from __future__ import annotations

import json

from pydantic import BaseModel, Field

from aifarm.domain.enums import FindingStatus


class FindingBody(BaseModel):
    status: FindingStatus
    location: str
    root_cause: str
    evidence: str
    severity: str
    confidence: float
    recommendation: str


class FinalAction(BaseModel):
    action: str
    finding: FindingBody | None = None


class ToolAction(BaseModel):
    action: str
    name: str | None = None
    path: str | None = None
    content: str | None = None
    arguments: dict = Field(default_factory=dict)


def parse_model_json(text: str) -> dict:
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("model response has no JSON object")
    payload = json.loads(text[start : end + 1])
    if not isinstance(payload, dict) or "action" not in payload:
        raise ValueError("model JSON has no action")
    return payload
