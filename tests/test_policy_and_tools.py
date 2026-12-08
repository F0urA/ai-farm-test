from pathlib import Path

import pytest

from aifarm.domain.enums import Autonomy
from aifarm.domain.errors import ToolDenied
from aifarm.domain.policy import effective_autonomy, writes_allowed
from aifarm.services.followups import research_followup
from aifarm.tools.sandbox import read_file, write_file
from uuid import uuid4


def test_agent_cannot_loosen_global_advisory():
    assert effective_autonomy(Autonomy.ADVISORY, Autonomy.SUPERVISED) is Autonomy.ADVISORY
    assert writes_allowed(effective_autonomy(Autonomy.ADVISORY, Autonomy.ASSISTED)) is False


def test_stricter_agent_wins_over_a_looser_farm():
    assert effective_autonomy(Autonomy.SUPERVISED, Autonomy.ADVISORY) is Autonomy.ADVISORY


def test_hypothesis_does_not_schedule_a_patch():
    assert research_followup(
        parent_id=uuid4(),
        service_id=uuid4(),
        finding={"status": "hypothesis"},
        global_mode=Autonomy.ASSISTED,
        agent_mode=Autonomy.ASSISTED,
        orchestration_mode="auto",
    ) is None


def test_manual_mode_does_not_schedule_a_patch():
    assert research_followup(
        parent_id=uuid4(),
        service_id=uuid4(),
        finding={"status": "confirmed"},
        global_mode=Autonomy.ASSISTED,
        agent_mode=Autonomy.ASSISTED,
        orchestration_mode="manual",
    ) is None


def test_supervised_patch_waits_for_approval():
    spec = research_followup(
        parent_id=uuid4(),
        service_id=uuid4(),
        finding={"status": "confirmed"},
        global_mode=Autonomy.SUPERVISED,
        agent_mode=Autonomy.SUPERVISED,
        orchestration_mode="auto",
    )
    assert spec["needs_approval"] is True
    assert spec["status"].value == "awaiting_approval"


def test_write_cannot_escape_the_workspace(tmp_path: Path):
    (tmp_path / "inside.txt").write_text("ok", encoding="utf-8")
    assert read_file(tmp_path, "inside.txt", {"workspace:read"}) == "ok"
    with pytest.raises(ToolDenied):
        read_file(tmp_path, "../outside.txt", {"workspace:read"})
    with pytest.raises(ToolDenied):
        write_file(tmp_path, "note.txt", "x", {"workspace:read"})
