"""Self-test for hooks/scripts/post_edit_check.py.

Runs the hook the way Claude Code does: a JSON event on stdin, CLAUDE_PROJECT_DIR in the
environment, and checks the exit code and stderr.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parents[1] / "hooks" / "scripts" / "post_edit_check.py"


class PostEditCheckTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.project = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def write(self, rel: str, content: str) -> Path:
        path = self.project / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def configure(self, config: dict) -> None:
        self.write(".claude/post-edit-checks.json", json.dumps(config))

    def run_hook(self, event: dict | str, **env: str) -> subprocess.CompletedProcess:
        stdin = event if isinstance(event, str) else json.dumps(event)
        base = {k: v for k, v in os.environ.items() if k != "DEV_SKILLS_POST_EDIT_CHECK"}
        full_env = {**base, "CLAUDE_PROJECT_DIR": str(self.project), **env}
        return subprocess.run(
            [sys.executable, str(HOOK)], input=stdin, capture_output=True, text=True, env=full_env, timeout=60
        )

    def edit_event(self, path: Path, tool: str = "Edit") -> dict:
        return {
            "hook_event_name": "PostToolUse",
            "tool_name": tool,
            "tool_input": {"file_path": str(path)},
            "tool_response": {"filePath": str(path)},
            "cwd": str(self.project),
        }

    # Built-in checks

    def test_valid_json_passes(self):
        path = self.write("data.json", '{"ok": true}')
        self.assertEqual(self.run_hook(self.edit_event(path)).returncode, 0)

    def test_invalid_json_fails_with_message_for_claude(self):
        path = self.write("data.json", '{"ok": true,}')
        result = self.run_hook(self.edit_event(path, tool="Write"))
        self.assertEqual(result.returncode, 2)
        self.assertIn("Post-edit check failed", result.stderr)
        self.assertIn("data.json", result.stderr)

    def test_python_syntax_error_fails(self):
        path = self.write("broken.py", "def f(:\n    pass\n")
        result = self.run_hook(self.edit_event(path))
        self.assertEqual(result.returncode, 2)
        self.assertIn("SyntaxError", result.stderr)

    def test_valid_python_passes(self):
        path = self.write("ok.py", "def f(x):\n    return x + 1\n")
        self.assertEqual(self.run_hook(self.edit_event(path)).returncode, 0)

    def test_shell_syntax_error_fails(self):
        path = self.write("run.sh", "if true; then\n  echo hi\n")
        self.assertEqual(self.run_hook(self.edit_event(path)).returncode, 2)

    def test_file_type_without_default_check_passes(self):
        path = self.write("Main.java", "class Main { broken")
        self.assertEqual(self.run_hook(self.edit_event(path)).returncode, 0)

    # Events the hook should ignore

    def test_other_tools_are_ignored(self):
        path = self.write("data.json", "{not json")
        event = self.edit_event(path)
        event["tool_name"] = "Read"
        self.assertEqual(self.run_hook(event).returncode, 0)

    def test_missing_file_path_is_ignored(self):
        event = {"tool_name": "Edit", "tool_input": {}}
        self.assertEqual(self.run_hook(event).returncode, 0)

    def test_deleted_file_is_ignored(self):
        event = self.edit_event(self.project / "gone.json")
        self.assertEqual(self.run_hook(event).returncode, 0)

    def test_malformed_stdin_does_not_break_the_session(self):
        self.assertEqual(self.run_hook("not json at all").returncode, 0)

    def test_can_be_turned_off(self):
        path = self.write("data.json", "{not json")
        result = self.run_hook(self.edit_event(path), DEV_SKILLS_POST_EDIT_CHECK="off")
        self.assertEqual(result.returncode, 0)

    def test_relative_path_resolves_against_project(self):
        self.write("data.json", "{not json")
        event = {"tool_name": "Edit", "tool_input": {"file_path": "data.json"}}
        self.assertEqual(self.run_hook(event).returncode, 2)

    # Project config

    def test_configured_check_failure_is_reported(self):
        self.configure({"checks": [{"glob": "*.java", "command": [sys.executable, "-c",
                        "import sys; print('Main.java:1: error: missing brace'); sys.exit(3)", "{file}"]}]})
        path = self.write("Main.java", "class Main {")
        result = self.run_hook(self.edit_event(path))
        self.assertEqual(result.returncode, 2)
        self.assertIn("missing brace", result.stderr)
        self.assertIn("exit 3", result.stderr)

    def test_configured_check_receives_file_path(self):
        script = "import sys; sys.exit(0 if sys.argv[1].endswith('Main.java') else 5)"
        self.configure({"checks": [{"glob": "*.java", "command": [sys.executable, "-c", script, "{file}"]}]})
        path = self.write("Main.java", "class Main {}")
        self.assertEqual(self.run_hook(self.edit_event(path)).returncode, 0)

    def test_string_command_is_split_without_a_shell(self):
        self.configure({"checks": [{"glob": "*.txt", "command": f'"{sys.executable}" -c "import sys; sys.exit(4)"'}]})
        path = self.write("notes.txt", "hello")
        self.assertEqual(self.run_hook(self.edit_event(path)).returncode, 2)

    def test_path_glob_limits_the_check(self):
        failing = [sys.executable, "-c", "import sys; sys.exit(1)"]
        self.configure({"checks": [{"glob": "src/main/**/*.java", "command": failing}]})
        inside = self.write("src/main/java/App.java", "class App {}")
        outside = self.write("tools/Gen.java", "class Gen {}")
        self.assertEqual(self.run_hook(self.edit_event(inside)).returncode, 2)
        self.assertEqual(self.run_hook(self.edit_event(outside)).returncode, 0)

    def test_config_replaces_built_in_checks(self):
        self.configure({"checks": []})
        path = self.write("data.json", "{not json")
        self.assertEqual(self.run_hook(self.edit_event(path)).returncode, 0)

    def test_missing_command_is_a_non_blocking_error(self):
        self.configure({"checks": [{"glob": "*.txt", "command": ["definitely-not-a-real-tool-xyz", "{file}"]}]})
        path = self.write("notes.txt", "hello")
        result = self.run_hook(self.edit_event(path))
        self.assertEqual(result.returncode, 1)
        self.assertIn("command not found", result.stderr)

    def test_timeout_is_a_non_blocking_error(self):
        self.configure({"timeout": 1, "checks": [{"glob": "*.txt", "command": [sys.executable, "-c",
                        "import time; time.sleep(5)"]}]})
        path = self.write("notes.txt", "hello")
        result = self.run_hook(self.edit_event(path))
        self.assertEqual(result.returncode, 1)
        self.assertIn("timed out", result.stderr)

    def test_bad_config_is_a_non_blocking_error(self):
        self.write(".claude/post-edit-checks.json", "{oops")
        path = self.write("data.json", "{}")
        result = self.run_hook(self.edit_event(path))
        self.assertEqual(result.returncode, 1)
        self.assertIn("bad config", result.stderr)

    def test_long_output_is_trimmed(self):
        self.configure({"checks": [{"glob": "*.txt", "command": [sys.executable, "-c",
                        "import sys; print('x' * 20000); sys.exit(1)"]}]})
        path = self.write("notes.txt", "hello")
        result = self.run_hook(self.edit_event(path))
        self.assertEqual(result.returncode, 2)
        self.assertIn("more characters", result.stderr)
        self.assertLess(len(result.stderr), 6000)


if __name__ == "__main__":
    unittest.main()
