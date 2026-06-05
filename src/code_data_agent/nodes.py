from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .memory import MemoryStore
from .sandbox import SandboxExecutor
from .state import AgentState, ReviewResult
from .tools import default_registry


class Planner:
    def __init__(self, memory: MemoryStore) -> None:
        self.memory = memory
        self.tools = default_registry()

    def __call__(self, state: AgentState) -> AgentState:
        if state.data_path:
            state.profile = self.tools.call("profile_csv", path=str(state.data_path))
        state.plan = [
            "Profile input data and identify numeric/categorical columns.",
            "Generate Python analysis code with explicit artifact outputs.",
            "Run generated code in sandbox before trusting any result.",
            "Review stdout, stderr, traceback and artifacts; reflect if score is low.",
            "Write a structured markdown report with citations to artifacts.",
        ]
        state.add_history("planner", {"plan": state.plan, "profile": state.profile})
        self.memory.append(state.run_id, "plan", {"plan": state.plan, "profile": state.profile})
        return state


class Coder:
    def __init__(self, memory: MemoryStore) -> None:
        self.memory = memory

    def __call__(self, state: AgentState) -> AgentState:
        state.code = self._generate_code(state)
        state.add_history("coder", {"repair_round": state.repair_round, "code": state.code})
        self.memory.append(state.run_id, "code", {"repair_round": state.repair_round, "code": state.code})
        return state

    def reflect(self, state: AgentState) -> AgentState:
        state.repair_round += 1
        state.code = self._generate_csv_fallback_code(state)
        state.add_history("coder_reflection", {"repair_round": state.repair_round, "code": state.code})
        self.memory.append(state.run_id, "reflection", {"round": state.repair_round, "code": state.code})
        return state

    def _generate_code(self, state: AgentState) -> str:
        task = state.task.replace('"""', "'''")
        return f'''
import json
import os
from pathlib import Path

import pandas as pd

task = """{task}"""
data_path = os.environ.get("INPUT_DATA")
out_dir = Path(os.environ.get("AGENT_OUTPUT_DIR", "artifacts"))
out_dir.mkdir(parents=True, exist_ok=True)

if not data_path:
    raise RuntimeError("INPUT_DATA is required for this analysis task")

df = pd.read_csv(data_path)
numeric_cols = df.select_dtypes(include="number").columns.tolist()
categorical_cols = [c for c in df.columns if c not in numeric_cols]
missing = {{col: int(df[col].isna().sum()) for col in df.columns}}

numeric_summary = {{}}
for col in numeric_cols:
    numeric_summary[col] = {{
        "min": float(df[col].min()),
        "max": float(df[col].max()),
        "mean": float(df[col].mean()),
        "median": float(df[col].median()),
    }}

top_categories = {{}}
for col in categorical_cols[:4]:
    top_categories[col] = {{str(k): int(v) for k, v in df[col].value_counts(dropna=True).head(5).items()}}

chart_path = out_dir / "top_category.svg"
if categorical_cols:
    col = categorical_cols[0]
    counts = df[col].value_counts(dropna=True).head(6)
    max_value = max([int(v) for v in counts.values] or [1])
    width, height = 760, 420
    left, top, bottom = 80, 54, 80
    chart_w, chart_h = width - left - 40, height - top - bottom
    bar_w = chart_w / max(len(counts), 1)
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{{width}}" height="{{height}}" viewBox="0 0 {{width}} {{height}}">',
        '<rect width="100%" height="100%" fill="#fbfbf8"/>',
        f'<text x="{{width/2}}" y="30" text-anchor="middle" font-family="Arial" font-size="20" fill="#202124">Top {{col}}</text>',
        f'<line x1="{{left}}" y1="{{height-bottom}}" x2="{{width-30}}" y2="{{height-bottom}}" stroke="#333"/>',
        f'<line x1="{{left}}" y1="{{top}}" x2="{{left}}" y2="{{height-bottom}}" stroke="#333"/>',
    ]
    for idx, (label, value) in enumerate(counts.items()):
        value = int(value)
        bar_h = value / max_value * chart_h
        x = left + idx * bar_w + 8
        y = height - bottom - bar_h
        safe_label = str(label).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")[:16]
        parts.append(f'<rect x="{{x:.2f}}" y="{{y:.2f}}" width="{{max(bar_w - 16, 4):.2f}}" height="{{bar_h:.2f}}" fill="#2f6f73"/>')
        parts.append(f'<text x="{{x + (bar_w - 16) / 2:.2f}}" y="{{y - 6:.2f}}" text-anchor="middle" font-family="Arial" font-size="12" fill="#202124">{{value}}</text>')
        parts.append(f'<text x="{{x + (bar_w - 16) / 2:.2f}}" y="{{height - 46}}" text-anchor="middle" font-family="Arial" font-size="12" fill="#202124">{{safe_label}}</text>')
    parts.append("</svg>")
    chart_path.write_text("\\n".join(parts), encoding="utf-8")

summary = {{
    "task": task,
    "rows": int(len(df)),
    "columns": list(map(str, df.columns)),
    "numeric_columns": numeric_cols,
    "categorical_columns": categorical_cols,
    "missing": missing,
    "numeric_summary": numeric_summary,
    "top_categories": top_categories,
    "artifacts": {{"chart": str(chart_path) if chart_path.exists() else None}},
}}
(out_dir / "analysis_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({{"rows": summary["rows"], "columns": summary["columns"], "artifact": "analysis_summary.json"}}, ensure_ascii=False))
'''.strip()

    def _generate_csv_fallback_code(self, state: AgentState) -> str:
        task = state.task.replace('"""', "'''")
        return f'''
import csv
import json
import os
from collections import Counter
from pathlib import Path

task = """{task}"""
data_path = os.environ.get("INPUT_DATA")
out_dir = Path(os.environ.get("AGENT_OUTPUT_DIR", "artifacts"))
out_dir.mkdir(parents=True, exist_ok=True)

if not data_path:
    raise RuntimeError("INPUT_DATA is required")

with open(data_path, "r", encoding="utf-8", newline="") as fh:
    rows = list(csv.DictReader(fh))
columns = list(rows[0].keys()) if rows else []
missing = {{col: sum(1 for row in rows if row.get(col, "") == "") for col in columns}}
numeric_summary = {{}}
categorical_columns = []
for col in columns:
    values = []
    numeric = True
    for row in rows:
        value = row.get(col, "")
        if value == "":
            continue
        try:
            values.append(float(value))
        except ValueError:
            numeric = False
            break
    if numeric and values:
        ordered = sorted(values)
        numeric_summary[col] = {{
            "min": min(values),
            "max": max(values),
            "mean": sum(values) / len(values),
            "median": ordered[len(ordered) // 2],
        }}
    else:
        categorical_columns.append(col)
top_categories = {{}}
for col in categorical_columns[:4]:
    top_categories[col] = dict(Counter(row.get(col, "") for row in rows if row.get(col, "")).most_common(5))
summary = {{
    "task": task,
    "rows": len(rows),
    "columns": columns,
    "numeric_columns": list(numeric_summary.keys()),
    "categorical_columns": categorical_columns,
    "missing": missing,
    "numeric_summary": numeric_summary,
    "top_categories": top_categories,
    "artifacts": {{}},
}}
(out_dir / "analysis_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({{"rows": summary["rows"], "columns": summary["columns"], "artifact": "analysis_summary.json"}}, ensure_ascii=False))
'''.strip()


class Executor:
    def __init__(self, memory: MemoryStore, use_docker: bool = False) -> None:
        self.memory = memory
        self.sandbox = SandboxExecutor(use_docker=use_docker)

    def __call__(self, state: AgentState) -> AgentState:
        result = self.sandbox.run(state.code, state.data_path)
        state.execution = result
        state.artifacts.update(result.artifacts)
        state.add_history("executor", {"returncode": result.returncode, "stdout": result.stdout, "stderr": result.stderr, "artifacts": result.artifacts})
        self.memory.append(
            state.run_id,
            "execution",
            {"returncode": result.returncode, "stdout": result.stdout, "stderr": result.stderr, "artifacts": result.artifacts},
        )
        return state


class Reviewer:
    def __init__(self, memory: MemoryStore, threshold: float = 0.78) -> None:
        self.memory = memory
        self.threshold = threshold

    def __call__(self, state: AgentState) -> AgentState:
        reasons: list[str] = []
        score = 0.2
        result = state.execution
        if result is None:
            reasons.append("No execution result was produced.")
            state.review = ReviewResult(score=0.0, passed=False, reasons=reasons, suggested_fix="Run code in sandbox.")
            return state
        if result.ok:
            score += 0.35
            reasons.append("Sandbox execution finished with return code 0.")
        else:
            reasons.append("Sandbox execution failed.")
        if "Traceback" in result.stderr:
            score -= 0.25
            reasons.append("Traceback detected in stderr.")
        if "analysis_summary.json" in result.artifacts:
            score += 0.3
            reasons.append("analysis_summary.json artifact was produced.")
            try:
                summary = json.loads(Path(result.artifacts["analysis_summary.json"]).read_text(encoding="utf-8"))
                if summary.get("rows", 0) > 0 and summary.get("columns"):
                    score += 0.15
                    reasons.append("Summary contains rows and columns.")
            except Exception:
                reasons.append("Summary artifact could not be parsed.")
        if result.stdout.strip():
            score += 0.05
            reasons.append("Execution produced stdout summary.")
        score = max(0.0, min(1.0, score))
        passed = score >= self.threshold
        suggested_fix = None
        if not passed:
            if "ModuleNotFoundError" in result.stderr:
                suggested_fix = "Switch to the stdlib CSV fallback implementation."
            else:
                suggested_fix = "Reflect on traceback and regenerate executable code."
        state.review = ReviewResult(score=score, passed=passed, reasons=reasons, suggested_fix=suggested_fix)
        state.add_history("reviewer", {"score": score, "passed": passed, "reasons": reasons, "suggested_fix": suggested_fix})
        self.memory.append(state.run_id, "review", {"score": score, "passed": passed, "reasons": reasons, "suggested_fix": suggested_fix})
        return state


class Reporter:
    def __init__(self, memory: MemoryStore) -> None:
        self.memory = memory

    def __call__(self, state: AgentState) -> AgentState:
        summary: dict[str, Any] = {}
        if state.execution and "analysis_summary.json" in state.execution.artifacts:
            summary_path = Path(state.execution.artifacts["analysis_summary.json"])
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
        lines = [
            "# 自动化代码与数据分析报告",
            "",
            f"- 任务: {state.task}",
            f"- Run ID: {state.run_id}",
            f"- 修复轮数: {state.repair_round}",
            f"- Reviewer score: {state.review.score:.2f}" if state.review else "- Reviewer score: n/a",
            "",
            "## 执行计划",
            *[f"{idx + 1}. {step}" for idx, step in enumerate(state.plan)],
            "",
            "## 数据理解",
            f"- 行数: {summary.get('rows', state.profile.get('rows', 'n/a'))}",
            f"- 列: {', '.join(map(str, summary.get('columns', []))) if summary else 'n/a'}",
            f"- 数值列: {', '.join(map(str, summary.get('numeric_columns', []))) if summary else 'n/a'}",
            f"- 类别列: {', '.join(map(str, summary.get('categorical_columns', []))) if summary else 'n/a'}",
            "",
            "## 结果摘要",
        ]
        numeric_summary = summary.get("numeric_summary", {})
        if numeric_summary:
            for column, stats in numeric_summary.items():
                lines.append(f"- {column}: mean={stats.get('mean'):.2f}, min={stats.get('min')}, max={stats.get('max')}")
        else:
            lines.append("- 未发现可汇总的数值列。")
        top_categories = summary.get("top_categories", {})
        if top_categories:
            lines.extend(["", "## 高频类别"])
            for column, values in top_categories.items():
                formatted = ", ".join(f"{key}={value}" for key, value in values.items())
                lines.append(f"- {column}: {formatted}")
        lines.extend(["", "## 审查意见"])
        if state.review:
            lines.extend(f"- {reason}" for reason in state.review.reasons)
            if not state.review.passed:
                lines.append("- 已达到自动修复上限或需要人工确认。")
        lines.extend(["", "## 产物"])
        if state.artifacts:
            lines.extend(f"- {name}: `{path}`" for name, path in state.artifacts.items())
        else:
            lines.append("- 无额外产物。")
        state.report = "\n".join(lines) + "\n"
        state.add_history("reporter", {"report": state.report})
        self.memory.append(state.run_id, "report", {"report": state.report})
        return state

