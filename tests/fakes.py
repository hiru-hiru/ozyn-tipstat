"""Scripted LLM fakes for layer-1 unit and integration tests."""

from __future__ import annotations

from collections.abc import Callable

from agent.llm import LLMError, ToolCall

ScriptItem = ToolCall | None | Callable[[str, str], ToolCall | None]
RoleScript = list[ScriptItem] | Callable[[str, str], ToolCall | None]


class FakeLLM:
    """Deterministic scripted LLM keyed by role."""

    def __init__(self, script: dict[str, RoleScript]) -> None:
        self._script: dict[str, RoleScript] = {
            role: (list(val) if isinstance(val, list) else val) for role, val in script.items()
        }
        self.calls: list[tuple[str, str]] = []

    def call(self, role: str, system: str, user: str, tools: list[dict]) -> ToolCall | None:
        self.calls.append((role, user))
        entry = self._script.get(role)
        if entry is None:
            raise AssertionError(f"no scripted reply for {role}")
        if callable(entry):
            return entry(system, user)
        if not entry:
            raise AssertionError(f"no scripted reply for {role}")
        item = entry.pop(0)
        return item(system, user) if callable(item) else item


class DownLLM:
    """LLM stub that simulates an unreachable or timing-out endpoint."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def call(self, role: str, system: str, user: str, tools: list[dict]) -> ToolCall | None:
        self.calls.append((role, user))
        raise LLMError("down")
