from __future__ import annotations

from pathlib import Path

from .memory import MemoryStore
from .nodes import Coder, Executor, Planner, Reporter, Reviewer
from .state import AgentState


class CodeDataAgent:
    """LangGraph-style workflow with a local fallback runner."""

    def __init__(
        self,
        root: Path | None = None,
        redis_url: str | None = None,
        max_repairs: int = 2,
        use_docker: bool = False,
    ) -> None:
        self.root = root or Path.cwd()
        self.max_repairs = max_repairs
        self.memory = MemoryStore("code-data-agent", self.root, redis_url)
        self.planner = Planner(self.memory)
        self.coder = Coder(self.memory)
        self.executor = Executor(self.memory, use_docker=use_docker)
        self.reviewer = Reviewer(self.memory)
        self.reporter = Reporter(self.memory)

    def run(self, task: str, data_path: str | Path | None = None) -> AgentState:
        state = AgentState(
            task=task,
            data_path=Path(data_path).resolve() if data_path else None,
            workdir=self.root,
            max_repairs=self.max_repairs,
        )
        state = self.planner(state)
        state = self.coder(state)
        while True:
            state = self.executor(state)
            state = self.reviewer(state)
            if state.review and state.review.passed:
                break
            if state.repair_round >= state.max_repairs:
                break
            state = self.coder.reflect(state)
        return self.reporter(state)

