from __future__ import annotations

import argparse
from pathlib import Path

from .graph import CodeDataAgent


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the code/data analysis agent.")
    subparsers = parser.add_subparsers(dest="command")
    run = subparsers.add_parser("run", help="Run an analysis task.")
    run.add_argument("--task", required=True, help="Natural language task.")
    run.add_argument("--data", required=True, help="CSV data path.")
    run.add_argument("--out", default="outputs/report.md", help="Markdown report path.")
    run.add_argument("--redis-url", default=None, help="Optional Redis URL.")
    run.add_argument("--max-repairs", type=int, default=2, help="Maximum reflection repair rounds.")
    run.add_argument("--use-docker", action="store_true", help="Run generated code in Docker when available.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command != "run":
        parser.print_help()
        return 1
    agent = CodeDataAgent(redis_url=args.redis_url, max_repairs=args.max_repairs, use_docker=args.use_docker)
    state = agent.run(args.task, args.data)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(state.report, encoding="utf-8")
    print(f"Report written to {out}")
    print(state.report)
    return 0 if state.review and state.review.passed else 2


if __name__ == "__main__":
    raise SystemExit(main())

