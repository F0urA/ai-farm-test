"""Untrusted API text is data. Control sequences are not interpreted."""

from __future__ import annotations

import re

_CSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_OSC = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
_OTHER = re.compile(r"\x1b[@-Z\\-_]")
_C0 = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def plain(value: object, *, secrets: tuple[str, ...] = ()) -> str:
    text = "" if value is None else str(value)
    text = _OSC.sub("", text)
    text = _CSI.sub("", text)
    text = _OTHER.sub("", text)
    text = _C0.sub("", text)
    for secret in secrets:
        if secret:
            text = text.replace(secret, "***")
    return text
