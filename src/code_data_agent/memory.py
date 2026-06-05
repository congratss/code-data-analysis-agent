from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class MemoryStore:
    """Redis-backed event memory with a JSONL fallback."""

    def __init__(self, namespace: str, root: Path, redis_url: str | None = None) -> None:
        self.namespace = namespace
        self.root = root
        self.redis = None
        if redis_url:
            try:
                import redis  # type: ignore

                self.redis = redis.from_url(redis_url, decode_responses=True)
                self.redis.ping()
            except Exception:
                self.redis = None
        self.path = root / ".agent_memory" / "events.jsonl"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def append(self, run_id: str, layer: str, payload: dict[str, Any]) -> None:
        event = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "namespace": self.namespace,
            "run_id": run_id,
            "layer": layer,
            "payload": self._compact(payload),
        }
        line = json.dumps(event, ensure_ascii=False, default=str)
        if self.redis is not None:
            key = f"{self.namespace}:{run_id}:{layer}"
            self.redis.rpush(key, line)
            return
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")

    def _compact(self, payload: dict[str, Any]) -> dict[str, Any]:
        compacted: dict[str, Any] = {}
        for key, value in payload.items():
            if isinstance(value, str) and len(value) > 2400:
                compacted[key] = value[:1400] + "\n...[compressed]...\n" + value[-600:]
            else:
                compacted[key] = value
        return compacted

