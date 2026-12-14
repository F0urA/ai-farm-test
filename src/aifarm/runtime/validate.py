"""Independent patch check. This path does not call a model.

A disabled validator leaves the task pending. Nothing here copies a diff
onto the service snapshot.
"""

from pathlib import Path

from aifarm.domain.enums import PatchStatus
from aifarm.runtime.box import LocalBox
from aifarm.runtime.runner import RunResult
from aifarm.storage.store import FarmStore


def validate_patch(store: FarmStore, data_dir: Path, task, box=None) -> RunResult:
    worktree = Path(str(task.input.get("worktree", "")))
    root = (data_dir / "work").resolve()
    try:
        worktree.resolve().relative_to(root)
    except ValueError:
        return RunResult(status="failed", error="worktree is outside the farm work directory")
    if not worktree.is_dir():
        return RunResult(status="failed", error="worktree is missing")
    checker = box or LocalBox(worktree)
    code, report = checker.run_unittest()
    collected = "Ran " in report and "Ran 0 tests" not in report
    passed = code == 0 and collected
    patch_id = task.input.get("patch_id")
    if patch_id:
        patch = store.get_patch(_uuid(patch_id))
        if patch is not None:
            patch.status = PatchStatus.VALIDATED if passed else PatchStatus.REJECTED
            patch.validation_report = report
            store.save_patch(patch)
    return RunResult(
        status="succeeded" if passed else "failed",
        output={"passed": passed, "report": report, "patch_id": patch_id},
        error=None if passed else "validation failed",
    )


def _uuid(value):
    from uuid import UUID

    return UUID(str(value))
