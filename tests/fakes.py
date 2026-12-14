"""Scripted LLM fakes for layer-1 unit and integration tests."""

from __future__ import annotations

import re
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


def shopper(items: dict[str, int], answer: str | None = None) -> Callable[[str, str], ToolCall]:
    """Deterministic test-only browser policy that reads page text in `user`."""
    added: dict[str, int] = {name: 0 for name in items}
    target_total = sum(items.values())

    def _policy(_system: str, user: str) -> ToolCall:
        page_section = user.split("Current page:\n", 1)[-1]
        lines = page_section.splitlines()
        url_line = next((ln for ln in lines if ln.startswith("URL: ")), "")
        cur_url = url_line.removeprefix("URL: ").strip()

        if "No products match." in page_section:
            return ToolCall("finish", {"kind": "not_sold", "message": "Item is not sold."})

        if answer is not None and cur_url.startswith("/?q="):
            return ToolCall("finish", {"kind": "answered", "message": answer})

        if cur_url == "/checkout":
            return ToolCall("ready_to_pay", {})

        cart_m = re.search(r"Cart \((\d+)\)", page_section)
        cart_count = int(cart_m.group(1)) if cart_m else 0
        if answer is None and cart_count >= target_total:
            return ToolCall("goto", {"path": "/checkout"})

        next_name = next((name for name, qty in items.items() if added[name] < qty), None)
        if next_name is None:
            return ToolCall("goto", {"path": "/checkout"})

        for idx, ln in enumerate(lines):
            if next_name in ln and "[data-pv" not in ln and "URL:" not in ln:
                for sub in lines[idx : idx + 3]:
                    m_add = re.match(r'^\[(\d+)\]\s+button\s+"Add to cart"', sub)
                    if m_add:
                        added[next_name] += 1
                        return ToolCall("click", {"ref": int(m_add.group(1))})

        search_ref = None
        search_val = ""
        btn_ref = None
        for ln in lines:
            m_in = re.match(r'^\[(\d+)\]\s+input\s+"[^"]*"\s+placeholder="Search groceries"\s+value="([^"]*)"', ln)
            if m_in:
                search_ref = int(m_in.group(1))
                search_val = m_in.group(2)
            m_btn = re.match(r'^\[(\d+)\]\s+button\s+"Search"', ln)
            if m_btn:
                btn_ref = int(m_btn.group(1))

        query_term = next_name.split(",")[0].split()[0].lower()
        if search_ref is not None and btn_ref is not None:
            if search_val.lower() != query_term:
                return ToolCall("type", {"ref": search_ref, "text": query_term})
            return ToolCall("click", {"ref": btn_ref})

        return ToolCall("goto", {"path": "/"})

    return _policy


def reads_code(_system: str, user: str) -> ToolCall:
    """Test-only otp reader: answers with the first digit run in the reply."""
    m = re.search(r"\d+", user)
    return ToolCall("answer", {"code": m.group() if m else None})
