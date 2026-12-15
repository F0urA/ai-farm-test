"""Runtime log lines for the panel. One line is one thing the farm did.

Secrets are stripped before the row is stored. A logging handler copies
other aifarm logger records into the same table, and skips lines that
note() already wrote.
"""

from __future__ import annotations

import logging
import re

_LEVELS = {"info", "warn", "error"}
_BEARER = re.compile(r"(?i)\bbearer\s+\S+")
_SK = re.compile(r"\bsk-[A-Za-z0-9_\-]{8,}")
_ASSIGNED = re.compile(r"(?i)\b(api[_-]?key|token|password|secret|authorization)\s*[:=]\s*\S+")
_MAX_TEXT = 4000


def scrub(text: str) -> str:
    cleaned = _BEARER.sub("Bearer [redacted]", str(text or ""))
    cleaned = _SK.sub("sk-[redacted]", cleaned)
    cleaned = _ASSIGNED.sub(lambda match: match.group(1) + "=[redacted]", cleaned)
    return cleaned[:_MAX_TEXT]


def note(store, level: str, tag: str, text: str) -> None:
    """Store one line and mirror it to stderr. A store failure does not stop the caller."""

    level = level if level in _LEVELS else "info"
    tag = str(tag or "farm").strip()[:40] or "farm"
    body = scrub(text).strip()
    if not body:
        return
    try:
        store.append_log(level, tag, body)
    except Exception:
        return
    logging.getLogger(f"aifarm.{tag}").log(_py_level(level), body, extra={"farmlog": True})


def install(store) -> None:
    logger = logging.getLogger("aifarm")
    logger.setLevel(logging.INFO)
    if any(isinstance(handler, FarmLogHandler) for handler in logger.handlers):
        return
    handler = FarmLogHandler(store)
    handler.setLevel(logging.INFO)
    logger.addHandler(handler)


class FarmLogHandler(logging.Handler):
    def __init__(self, store) -> None:
        super().__init__()
        self.store = store

    def emit(self, record: logging.LogRecord) -> None:
        if getattr(record, "farmlog", False):
            return
        if record.name != "aifarm" and not record.name.startswith("aifarm."):
            return
        try:
            text = record.getMessage()
            if record.exc_info:
                import traceback

                text = text + "\n" + "".join(traceback.format_exception(*record.exc_info))
            tag = record.name.removeprefix("aifarm.").strip(".") or "farm"
            level = "error" if record.levelno >= logging.ERROR else "warn" if record.levelno >= logging.WARNING else "info"
            self.store.append_log(level, tag[:40], scrub(text).strip() or "(empty)")
        except Exception:
            return


def _py_level(level: str) -> int:
    if level == "error":
        return logging.ERROR
    if level == "warn":
        return logging.WARNING
    return logging.INFO
