"""Copy a service into a git snapshot and add a worktree per patch task.

The fixture directory itself is never the git worktree. Writes stay under data_dir.
"""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import threading
from pathlib import Path

_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def tree_hash(source: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(source.rglob("*")):
        if not path.is_file():
            continue
        if "__pycache__" in path.parts or ".git" in path.parts:
            continue
        digest.update(path.relative_to(source).as_posix().encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
    return digest.hexdigest()


def ensure_snapshot(source: Path, snapshot: Path) -> Path:
    source = source.resolve()
    snapshot = snapshot.resolve()
    with _snapshot_lock(snapshot):
        return _ensure_snapshot(source, snapshot)


def _snapshot_lock(snapshot: Path) -> threading.Lock:
    with _locks_guard:
        lock = _locks.get(str(snapshot))
        if lock is None:
            lock = threading.Lock()
            _locks[str(snapshot)] = lock
        return lock


def _ensure_snapshot(source: Path, snapshot: Path) -> Path:
    current = tree_hash(source)
    marker = snapshot / ".aifarm-source-hash"
    if snapshot.exists() and marker.is_file() and marker.read_text(encoding="utf-8").strip() == current:
        return snapshot
    if snapshot.exists():
        _remove_worktrees(snapshot)
        shutil.rmtree(snapshot)
    shutil.copytree(
        source,
        snapshot,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".git"),
    )
    _git(snapshot, ["init"])
    _git(snapshot, ["config", "user.email", "aifarm@localhost"])
    _git(snapshot, ["config", "user.name", "aifarm"])
    marker.write_text(current + "\n", encoding="utf-8")
    _git(snapshot, ["add", "."])
    _git(snapshot, ["commit", "-m", "snapshot"])
    return snapshot


def add_worktree(snapshot: Path, dest: Path) -> Path:
    dest = dest.resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        raise FileExistsError(dest)
    _git(snapshot, ["worktree", "add", "--detach", str(dest), "HEAD"])
    return dest


def _remove_worktrees(snapshot: Path) -> None:
    if not (snapshot / ".git").exists():
        return
    completed = subprocess.run(
        ["git", "worktree", "list", "--porcelain"],
        cwd=snapshot,
        capture_output=True,
        text=True,
        check=False,
    )
    for line in completed.stdout.splitlines():
        if not line.startswith("worktree "):
            continue
        path = Path(line.split(" ", 1)[1])
        if path.resolve() == snapshot.resolve():
            continue
        subprocess.run(["git", "worktree", "remove", "--force", str(path)], cwd=snapshot, check=False)
        if path.exists():
            shutil.rmtree(path, ignore_errors=True)


def _git(cwd: Path, args: list[str]) -> None:
    completed = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.strip() or f"git {' '.join(args)} failed")
