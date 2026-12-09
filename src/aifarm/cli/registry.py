"""One registry for every slash command. Handlers do not grow their own parsers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable


@dataclass
class CommandSpec:
    name: str
    summary: str
    usage: str
    handler: Callable
    available: bool = True
    unavailable_reason: str = ""
    examples: tuple[str, ...] = field(default_factory=tuple)


class Registry:
    def __init__(self) -> None:
        self._commands: dict[str, CommandSpec] = {}

    def add(self, spec: CommandSpec) -> None:
        self._commands[spec.name] = spec

    def get(self, name: str) -> CommandSpec | None:
        return self._commands.get(name)

    def all(self) -> list[CommandSpec]:
        return [self._commands[name] for name in sorted(self._commands)]

    def matching(self, prefix: str) -> list[CommandSpec]:
        return [spec for spec in self.all() if spec.name.startswith(prefix)]
