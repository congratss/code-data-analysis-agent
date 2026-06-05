from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "src"))

from code_data_agent import CodeDataAgent
from code_data_agent.tools import profile_csv


class CodeDataAgentTest(unittest.TestCase):
    def test_profile_csv(self) -> None:
        profile = profile_csv(str(PROJECT / "examples" / "sales.csv"))
        self.assertEqual(profile["rows"], 12)
        self.assertTrue(any(column["name"] == "revenue" for column in profile["columns"]))

    def test_agent_runs_execution_first_workflow(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            agent = CodeDataAgent(root=Path(tmp), max_repairs=1, use_docker=False)
            state = agent.run("Analyze sales revenue by region", PROJECT / "examples" / "sales.csv")
            self.assertIsNotNone(state.execution)
            self.assertIsNotNone(state.review)
            self.assertTrue(state.review.passed, state.review.reasons)
            self.assertIn("自动化代码与数据分析报告", state.report)
            self.assertIn("analysis_summary.json", state.artifacts)


if __name__ == "__main__":
    unittest.main()

