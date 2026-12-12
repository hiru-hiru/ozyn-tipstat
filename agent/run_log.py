"""JSON-lines run logger with automatic OTP/code masking."""

from __future__ import annotations

import json
import time
from pathlib import Path

from agent.config import RUN_LOG_DIR

_MASKED_FIELDS = frozenset({"otp", "code"})


class RunLog:
    """Append-only JSONL log for one agent run."""

    def __init__(self, run_id: str, directory: str = RUN_LOG_DIR) -> None:
        self.run_id = run_id
        dir_path = Path(directory)
        dir_path.mkdir(parents=True, exist_ok=True)
        self.path = dir_path / f"{run_id}.jsonl"

    def event(self, kind: str, **fields: object) -> None:
        record: dict[str, object] = {
            "ts": round(time.time(), 3),
            "run_id": self.run_id,
            "kind": kind,
        }
        for key, value in fields.items():
            record[key] = "******" if key in _MASKED_FIELDS else value
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
