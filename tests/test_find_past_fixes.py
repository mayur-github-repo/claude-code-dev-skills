"""Tests for skills/defect-history-check/scripts/find_past_fixes.py against a throwaway git repo."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "defect-history-check" / "scripts" / "find_past_fixes.py"

ORIGINAL = """class PaymentClient {
    Result charge(Body body) {
        return Result.of(body.amount());
    }

    void close() {
        conn.close();
    }
}
"""

FIXED = """class PaymentClient {
    Result charge(Body body) {
        if (body == null) return Result.empty();
        return Result.of(body.amount());
    }

    void close() {
        conn.close();
    }
}
"""


class FindPastFixesTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        self.git("init", "-q")
        self.git("config", "user.email", "test@example.com")
        self.git("config", "user.name", "Test")
        self.git("config", "commit.gpgsign", "false")
        self.commit("PaymentClient.java", ORIGINAL, "Add payment client")
        self.commit("PaymentClient.java", FIXED, "Fix NPE when gateway returns empty body")
        self.commit("README.md", "docs\n", "Update docs")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def git(self, *args: str) -> str:
        env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        return subprocess.run(["git", *args], cwd=self.repo, check=True, capture_output=True, text=True, env=env).stdout

    def commit(self, name: str, content: str, message: str) -> None:
        (self.repo / name).write_text(content, encoding="utf-8")
        self.git("add", name)
        self.git("commit", "-q", "-m", message)

    def run_script(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args], cwd=self.repo, capture_output=True, text=True, timeout=60
        )

    def report(self, *args: str) -> dict:
        result = self.run_script("--json", *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_flags_change_that_deletes_a_fix_line(self):
        (self.repo / "PaymentClient.java").write_text(ORIGINAL.replace("amount()", "amount() * 2"), encoding="utf-8")
        self.git("add", "PaymentClient.java")

        report = self.report()

        self.assertTrue(report["regression_risk"])
        entry = report["files"][0]
        self.assertEqual(entry["path"], "PaymentClient.java")
        fix = entry["fix_commits"][0]
        self.assertEqual(fix["subject"], "Fix NPE when gateway returns empty body")
        self.assertIn("if (body == null) return Result.empty();", fix["reverted_lines"])
        self.assertIn("charge", fix["same_functions"])

    def test_strict_mode_exits_1_on_regression_risk(self):
        (self.repo / "PaymentClient.java").write_text(ORIGINAL, encoding="utf-8")
        self.git("add", "PaymentClient.java")
        self.assertEqual(self.run_script("--strict").returncode, 1)

    def test_unrelated_change_in_fixed_file_is_not_a_regression(self):
        (self.repo / "PaymentClient.java").write_text(FIXED.replace("conn.close();", "conn.close(true);"), encoding="utf-8")
        self.git("add", "PaymentClient.java")

        report = self.report()

        self.assertFalse(report["regression_risk"])
        fix = report["files"][0]["fix_commits"][0]
        self.assertEqual(fix["reverted_lines"], [])
        self.assertNotIn("charge", fix["same_functions"])
        self.assertEqual(self.run_script("--strict").returncode, 0)

    def test_unstaged_change_is_used_when_nothing_is_staged(self):
        (self.repo / "PaymentClient.java").write_text(ORIGINAL, encoding="utf-8")
        self.assertTrue(self.report()["regression_risk"])

    def test_file_without_fix_history(self):
        (self.repo / "README.md").write_text("more docs\n", encoding="utf-8")
        report = self.report()
        self.assertEqual(report["files"][0]["fix_commit_count"], 0)
        self.assertFalse(report["regression_risk"])

    def test_custom_keywords(self):
        self.commit("README.md", "docs v2\n", "PROJ-42 wrong heading")
        (self.repo / "README.md").write_text("docs v3\n", encoding="utf-8")
        self.assertEqual(self.report()["files"][0]["fix_commit_count"], 0)
        self.assertEqual(self.report("--keywords", r"^PROJ-\d+")["files"][0]["fix_commit_count"], 1)

    def test_clean_tree_reports_nothing(self):
        result = self.run_script()
        self.assertEqual(result.returncode, 0)
        self.assertIn("No changed files", result.stdout)

    def test_base_ref_compares_branch(self):
        self.git("checkout", "-q", "-b", "feature")
        self.commit("PaymentClient.java", ORIGINAL, "Simplify charge")
        report = self.report("--base", "HEAD~1")
        self.assertTrue(report["regression_risk"])

    def test_sql_comment_lines_do_not_confuse_the_parser(self):
        self.commit("schema.sql", "-- orders table\nCREATE TABLE orders (id INT);\n", "Add schema")
        (self.repo / "schema.sql").write_text("CREATE TABLE orders (id BIGINT);\n", encoding="utf-8")
        paths = [f["path"] for f in self.report()["files"]]
        self.assertEqual(paths, ["schema.sql"])

    def test_not_a_git_repo_exits_2(self):
        with tempfile.TemporaryDirectory() as empty:
            result = subprocess.run([sys.executable, str(SCRIPT)], cwd=empty, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)


if __name__ == "__main__":
    unittest.main()
