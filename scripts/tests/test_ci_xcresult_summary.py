"""Regression tests for the xcresulttool test summary gate."""
import json
import subprocess
import sys
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "ci_xcresult_summary.py"


class UnitSummaryTests(unittest.TestCase):
    def run_gate(self, **changes):
        summary = dict(result="Passed", totalTestCount=4, passedTests=3, failedTests=0,
                       skippedTests=1, expectedFailures=0)
        return subprocess.run(
            [sys.executable, str(SCRIPT)], input=json.dumps(summary | changes),
            capture_output=True, text=True,
        )

    def test_reports_actual_counts(self):
        run = self.run_gate()
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("3 passed, 0 failed, 1 skipped", run.stdout)

    def test_names_each_failure_and_its_reason(self):
        run = self.run_gate(result="Failed", failedTests=1, passedTests=2, testFailures=[
            dict(testIdentifierString="BuyTests/testBuy()", failureText="none is not\nequal to base")])
        self.assertEqual(run.returncode, 1)
        self.assertIn("::error::BuyTests/testBuy(): none is not equal to base", run.stderr)

    def test_rejects_empty_skipped_failing_and_invalid_runs(self):
        for changes in (
            dict(totalTestCount=0, passedTests=0, skippedTests=0),
            dict(passedTests=0, skippedTests=4),
            dict(result="Failed"),
            dict(failedTests=1, passedTests=2),
            dict(passedTests="3"),
        ):
            with self.subTest(changes=changes):
                run = self.run_gate(**changes)
                self.assertEqual(run.returncode, 1, run.stderr)
                self.assertIn("::error::", run.stderr)
