from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import uuid4


@dataclass
class ExecutionResult:
    returncode: int
    stdout: str
    stderr: str
    artifacts: dict[str, str] = field(default_factory=dict)
    elapsed_seconds: float = 0.0

    @property
    def ok(self) -> bool:
        return self.returncode == 0


@dataclass
class ReviewResult:
    score: float
    passed: bool
    reasons: list[str] = field(default_factory=list)
    suggested_fix: str | None = None


@dataclass
class AgentState:
    task: str
    data_path: Path | None = None
    workdir: Path = field(default_factory=lambda: Path.cwd())
    run_id: str = field(default_factory=lambda: uuid4().hex[:12])
    plan: list[str] = field(default_factory=list)
    profile: dict[str, Any] = field(default_factory=dict)
    code: str = ""
    execution: ExecutionResult | None = None
    review: ReviewResult | None = None
    report: str = ""
    repair_round: int = 0
    max_repairs: int = 2
    artifacts: dict[str, str] = field(default_factory=dict)
    history: list[dict[str, Any]] = field(default_factory=list)

    def add_history(self, node: str, payload: dict[str, Any]) -> None:
        self.history.append({"node": node, "payload": payload})

