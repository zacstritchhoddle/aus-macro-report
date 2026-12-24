"""Checks on how the tests and the update run in CI. The workflow cannot be run here, so its text is checked for
the steps that keep an update from being lost or published untested."""
import ast
import os
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github" / "workflows" / "update.yml"


class TestFileTests(unittest.TestCase):
    def test_no_test_file_stops_before_its_last_class(self):
        """unittest.main() in a __main__ guard placed before a class leaves that class out of a direct run."""
        for path in sorted((ROOT / "tests").glob("test_*.py")):
            body = ast.parse(path.read_text(encoding="utf-8")).body
            guards = [i for i, node in enumerate(body) if isinstance(node, ast.If)
                      and "__main__" in ast.unparse(node.test)]
            with self.subTest(path.name):
                self.assertTrue(all(i == len(body) - 1 for i in guards), "__main__ guard is not the last statement")

    def test_in_ci_the_fetched_data_is_present(self):
        """Data-dependent tests skip without data/; in CI that would hide them, so CI fails instead."""
        if not os.environ.get("GITHUB_ACTIONS"):
            self.skipTest("only checked in CI")
        self.assertTrue((ROOT / "data" / "manifest.json").exists(), "data/manifest.json is missing in CI")


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text(encoding="utf-8")

    def step(self, name):
        m = re.search(rf"- name: {re.escape(name)}\n(.*?)(?=\n      - |\Z)", self.text, re.S)
        self.assertIsNotNone(m, name)
        return m.group(1)

    def test_changes_to_tests_and_pull_requests_run_the_tests(self):
        push = re.search(r"\n  push:\n(.*?)\n  \w", self.text, re.S).group(1)
        self.assertIn('"tests/**"', push)
        self.assertRegex(self.text, r"\n  pull_request:\n")
        self.assertRegex(self.text, r"test:\n    if: github.event_name == 'pull_request'")
        self.assertRegex(self.text, r"update:\n    if: github.event_name != 'pull_request'")

    def test_both_test_runners_run_before_publishing(self):
        test = self.step("Test")
        self.assertIn('python -m unittest discover -s tests -p "test_*.py"', test)
        self.assertIn("python -m pytest", test)
        self.assertIn("pytest", (ROOT / "requirements-dev.txt").read_text())

    def test_the_run_starts_from_main_and_rebases_before_pushing(self):
        self.assertRegex(self.text, r"actions/checkout@v\d+\n        with:\n          ref: main")
        publish = self.step("Check for secrets and publish")
        order = [publish.index(s) for s in ("git commit", "git fetch -q origin main", "git rebase -q origin/main",
                                            "git push -q origin HEAD:main")]
        self.assertEqual(order, sorted(order))
        self.assertIn("git rebase --abort", publish)

    def test_the_secret_scan_covers_github_tokens(self):
        publish = self.step("Check for secrets and publish")
        pattern = re.search(r"grep -iqE '([^']+)'", publish).group(1)
        for token in ("ghs_" + "A" * 36, "gho_" + "b" * 36, "ghp_" + "c" * 36, "ghu_" + "d" * 40, "ghr_" + "e" * 36):
            self.assertRegex(token, pattern)
        self.assertNotRegex('"retrieved_at": "2026-12-18T06:00:00Z"', pattern)

    def test_reading_stops_well_inside_the_job_time_limit(self):
        job = int(re.search(r"update:.*?timeout-minutes: (\d+)", self.text, re.S).group(1))
        deadline = float(re.search(r"--deadline-minutes (\d+(?:\.\d+)?)", self.step("Fetch every source")).group(1))
        self.assertLessEqual(deadline, job - 5)


if __name__ == "__main__":
    unittest.main()
