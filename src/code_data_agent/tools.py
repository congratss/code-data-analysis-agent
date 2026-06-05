from __future__ import annotations

import csv
import json
import math
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]
    fn: Callable[..., Any]

    def as_function_schema(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        self._tools[spec.name] = spec

    def call(self, name: str, **kwargs: Any) -> Any:
        if name not in self._tools:
            raise KeyError(f"Unknown tool: {name}")
        return self._tools[name].fn(**kwargs)

    def schemas(self) -> list[dict[str, Any]]:
        return [tool.as_function_schema() for tool in self._tools.values()]


def read_file(path: str, max_chars: int = 8000) -> str:
    text = Path(path).read_text(encoding="utf-8")
    return text[:max_chars]


def profile_csv(path: str) -> dict[str, Any]:
    try:
        import pandas as pd

        df = pd.read_csv(path)
        columns: list[dict[str, Any]] = []
        for name in df.columns:
            series = df[name]
            column: dict[str, Any] = {
                "name": str(name),
                "dtype": str(series.dtype),
                "missing": int(series.isna().sum()),
                "unique": int(series.nunique(dropna=True)),
                "sample": [str(v) for v in series.dropna().head(3).tolist()],
            }
            if pd.api.types.is_numeric_dtype(series):
                column["stats"] = {
                    "min": _finite(series.min()),
                    "max": _finite(series.max()),
                    "mean": _finite(series.mean()),
                    "median": _finite(series.median()),
                }
            columns.append(column)
        return {
            "rows": int(len(df)),
            "columns": columns,
            "preview": df.head(5).to_dict(orient="records"),
        }
    except Exception:
        return _profile_csv_stdlib(path)


def query_sql(csv_path: str, sql: str) -> list[dict[str, Any]]:
    import pandas as pd

    df = pd.read_csv(csv_path)
    con = sqlite3.connect(":memory:")
    try:
        df.to_sql("data", con, index=False, if_exists="replace")
        rows = con.execute(sql).fetchall()
        columns = [description[0] for description in con.execute(sql).description or []]
        return [dict(zip(columns, row)) for row in rows]
    finally:
        con.close()


def make_svg_bar_chart(labels: list[str], values: list[float], output_path: str, title: str = "Chart") -> str:
    width, height = 760, 420
    margin_left, margin_bottom, margin_top = 80, 80, 54
    chart_w = width - margin_left - 40
    chart_h = height - margin_top - margin_bottom
    max_value = max(values) if values else 1.0
    max_value = max(max_value, 1.0)
    bar_w = chart_w / max(len(values), 1)
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#fbfbf8"/>',
        f'<text x="{width / 2}" y="30" text-anchor="middle" font-family="Arial" font-size="20" fill="#202124">{_xml(title)}</text>',
        f'<line x1="{margin_left}" y1="{height - margin_bottom}" x2="{width - 30}" y2="{height - margin_bottom}" stroke="#333"/>',
        f'<line x1="{margin_left}" y1="{margin_top}" x2="{margin_left}" y2="{height - margin_bottom}" stroke="#333"/>',
    ]
    for idx, (label, value) in enumerate(zip(labels, values)):
        bar_h = (float(value) / max_value) * chart_h
        x = margin_left + idx * bar_w + 8
        y = height - margin_bottom - bar_h
        parts.append(f'<rect x="{x:.2f}" y="{y:.2f}" width="{max(bar_w - 16, 4):.2f}" height="{bar_h:.2f}" fill="#2f6f73"/>')
        parts.append(f'<text x="{x + (bar_w - 16) / 2:.2f}" y="{y - 6:.2f}" text-anchor="middle" font-family="Arial" font-size="12" fill="#202124">{value:g}</text>')
        parts.append(f'<text x="{x + (bar_w - 16) / 2:.2f}" y="{height - 46}" text-anchor="middle" font-family="Arial" font-size="12" fill="#202124">{_xml(label[:16])}</text>')
    parts.append("</svg>")
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(parts), encoding="utf-8")
    return str(path)


def default_registry() -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(
        ToolSpec(
            name="read_file",
            description="Read a UTF-8 text file with a max character limit.",
            parameters={"type": "object", "properties": {"path": {"type": "string"}}},
            fn=read_file,
        )
    )
    registry.register(
        ToolSpec(
            name="profile_csv",
            description="Profile a CSV file, including columns, missing values and numeric stats.",
            parameters={"type": "object", "properties": {"path": {"type": "string"}}},
            fn=profile_csv,
        )
    )
    registry.register(
        ToolSpec(
            name="query_sql",
            description="Run SQL against a CSV loaded as table named data.",
            parameters={"type": "object", "properties": {"csv_path": {"type": "string"}, "sql": {"type": "string"}}},
            fn=query_sql,
        )
    )
    registry.register(
        ToolSpec(
            name="make_svg_bar_chart",
            description="Create a simple SVG bar chart.",
            parameters={"type": "object", "properties": {"labels": {"type": "array"}, "values": {"type": "array"}, "output_path": {"type": "string"}}},
            fn=make_svg_bar_chart,
        )
    )
    return registry


def _profile_csv_stdlib(path: str) -> dict[str, Any]:
    with Path(path).open("r", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    columns: list[dict[str, Any]] = []
    names = list(rows[0].keys()) if rows else []
    for name in names:
        values = [row.get(name, "") for row in rows]
        missing = sum(1 for value in values if value == "")
        numeric = [_to_float(value) for value in values if _to_float(value) is not None]
        column: dict[str, Any] = {
            "name": name,
            "dtype": "number" if len(numeric) == len(values) - missing else "string",
            "missing": missing,
            "unique": len(set(value for value in values if value != "")),
            "sample": [value for value in values if value != ""][:3],
        }
        if numeric:
            column["stats"] = {
                "min": min(numeric),
                "max": max(numeric),
                "mean": sum(numeric) / len(numeric),
                "median": sorted(numeric)[len(numeric) // 2],
            }
        columns.append(column)
    return {"rows": len(rows), "columns": columns, "preview": rows[:5]}


def _to_float(value: str) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
        if math.isfinite(number):
            return number
    except Exception:
        pass
    return None


def _xml(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )

