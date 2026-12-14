"""OpenAI-compatible LLM client and tool schema helpers."""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from agent.config import MODEL_MAX_TOKENS, MODEL_TIMEOUT_S


@dataclass(frozen=True)
class ToolCall:
    name: str
    args: dict


class LLMError(RuntimeError):
    """Raised when the LLM endpoint fails or configuration is missing."""


class LLM(Protocol):
    def call(self, role: str, system: str, user: str, tools: list[dict]) -> ToolCall | None:
        ...


def tool(name: str, description: str, properties: dict, required: list[str]) -> dict:
    """Build an OpenAI function-calling tool schema."""
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required,
            },
        },
    }


class OpenAICompatLLM:
    """Minimal urllib client for an OpenAI-compatible /chat/completions endpoint."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        timeout_s: int = MODEL_TIMEOUT_S,
        max_tokens: int = MODEL_MAX_TOKENS,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout_s = timeout_s
        self.max_tokens = max_tokens
        self.calls: list[dict] = []

    def call(self, role: str, system: str, user: str, tools: list[dict]) -> ToolCall | None:
        body: dict = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0,
            "max_tokens": self.max_tokens,
        }
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"

        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        for attempt in (1, 2):
            t0 = time.monotonic()
            try:
                with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                break
            except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
                # retry a rate limit or server error once; not timeouts, a second 90 s wait could pass the eval's 600 s cap
                code = getattr(exc, "code", None) or 0
                if attempt == 2 or not (code == 429 or code >= 500):
                    raise LLMError(f"LLM request failed ({role}): {exc}") from exc

        secs = round(time.monotonic() - t0, 3)
        usage = data.get("usage") or {}
        self.calls.append(
            {
                "role": role,
                "secs": secs,
                "prompt_tokens": usage.get("prompt_tokens", 0),
                "completion_tokens": usage.get("completion_tokens", 0),
            }
        )

        choices = data.get("choices") or []
        if not choices:
            return None
        msg = choices[0].get("message") or {}
        tcs = msg.get("tool_calls") or []
        if not tcs:
            return None
        fn = tcs[0].get("function") or {}
        name = fn.get("name")
        raw_args = fn.get("arguments", {})
        if not isinstance(name, str) or not name:
            return None
        try:
            args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
        except (json.JSONDecodeError, TypeError):
            return None
        if not isinstance(args, dict):
            return None
        return ToolCall(name=name, args=args)


ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


def _read_env_file(path: Path) -> dict[str, str]:
    """KEY=value lines; blank lines and # comments skipped, surrounding quotes removed."""
    if not path.is_file():
        return {}
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
            val = val[1:-1]
        values[key.strip()] = val
    return values


def from_env(env_file: Path = ENV_FILE) -> OpenAICompatLLM:
    """Create an OpenAICompatLLM from LLM_BASE_URL, LLM_API_KEY, and LLM_MODEL.

    Values come from the .env file at the repo root; a variable already set in the
    environment wins, so the eval runner and CI can still pass their own."""
    file_values = _read_env_file(env_file)
    values: dict[str, str] = {}
    for var in ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"):
        val = os.environ.get(var, "").strip() or file_values.get(var, "").strip()
        if not val:
            raise LLMError(f"Missing {var}: set it in {env_file} (copy .env.example)")
        values[var] = val
    return OpenAICompatLLM(
        base_url=values["LLM_BASE_URL"],
        api_key=values["LLM_API_KEY"],
        model=values["LLM_MODEL"],
    )
