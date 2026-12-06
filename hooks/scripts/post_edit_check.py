#!/usr/bin/env python3
"""PostToolUse hook: run a fast check on each file Claude writes or edits.

Claude Code sends the tool call as JSON on stdin. This script picks the edited file from
tool_input.file_path, finds a check for it and runs it. When the check fails it exits 2 and
writes the check output to stderr, which Claude Code shows to Claude so it can fix the file
straight away. It never blocks or undoes the edit itself.

Checks come from <project>/.claude/post-edit-checks.json when that file exists, for example:

    {
      "timeout": 60,
      "checks": [
        {"glob": "*.ts",  "command": ["npx", "--no-install", "eslint", "{file}"]},
        {"glob": "src/main/java/**/*.java", "command": "mvn -q -o compile"}
      ]
    }

Without that file a small set of built-in syntax checks runs (JSON, Python, shell, and ESLint
for JS/TS when the project has it installed). Set DEV_SKILLS_POST_EDIT_CHECK=off to turn the
hook off for a session.

Exit codes: 0 = passed or nothing to check, 2 = check failed (stderr goes to Claude),
1 = the check could not run (shown to the user, not to Claude).
"""

from __future__ import annotations

import fnmatch
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

CONFIG_NAME = os.path.join(".claude", "post-edit-checks.json")
EDIT_TOOLS = {"Write", "Edit", "MultiEdit"}
MAX_OUTPUT = 4000
DEFAULT_TIMEOUT = 60
JS_EXTENSIONS = {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts"}


def read_event() -> dict:
    try:
        data = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def load_config(project_dir: Path) -> dict | None:
    path = project_dir / CONFIG_NAME
    if not path.is_file():
        return None
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ConfigError(f"{path}: {exc}") from exc
    if not isinstance(config, dict) or not isinstance(config.get("checks", []), list):
        raise ConfigError(f"{path}: expected an object with a 'checks' list")
    return config


class ConfigError(Exception):
    pass


def glob_matches(pattern: str, file_path: Path, project_dir: Path) -> bool:
    if "/" not in pattern:
        return fnmatch.fnmatch(file_path.name, pattern)
    try:
        rel = file_path.resolve().relative_to(project_dir.resolve()).as_posix()
    except ValueError:
        return False
    # fnmatch's "*" already crosses "/", so "**/" only needs to also match zero directories.
    return fnmatch.fnmatch(rel, pattern) or fnmatch.fnmatch(rel, pattern.replace("**/", ""))


def configured_commands(config: dict, file_path: Path, project_dir: Path) -> list[list[str]]:
    commands = []
    for check in config.get("checks", []):
        if not isinstance(check, dict) or "glob" not in check or "command" not in check:
            continue
        if not glob_matches(str(check["glob"]), file_path, project_dir):
            continue
        command = check["command"]
        argv = shlex.split(command) if isinstance(command, str) else [str(part) for part in command]
        commands.append([part.replace("{file}", str(file_path)) for part in argv])
    return commands


def default_commands(file_path: Path, project_dir: Path) -> list[list[str]]:
    suffix = file_path.suffix.lower()
    if suffix == ".json":
        return [[sys.executable, "-c", "import json,sys; json.load(open(sys.argv[1], encoding='utf-8'))", str(file_path)]]
    if suffix == ".py":
        return [[sys.executable, "-m", "py_compile", str(file_path)]]
    if suffix in {".sh", ".bash"}:
        return [["bash", "-n", str(file_path)]]
    if suffix in JS_EXTENSIONS:
        eslint = project_dir / "node_modules" / ".bin" / "eslint"
        if eslint.exists():
            return [[str(eslint), str(file_path)]]
    return []


def trim(text: str) -> str:
    text = text.strip()
    if len(text) <= MAX_OUTPUT:
        return text
    return text[:MAX_OUTPUT] + f"\n... ({len(text) - MAX_OUTPUT} more characters)"


def main() -> int:
    if os.environ.get("DEV_SKILLS_POST_EDIT_CHECK", "").lower() in {"off", "0", "false", "no"}:
        return 0

    event = read_event()
    if event.get("tool_name") not in EDIT_TOOLS:
        return 0
    raw_path = (event.get("tool_input") or {}).get("file_path")
    if not raw_path:
        return 0

    project_dir = Path(os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd") or os.getcwd())
    file_path = Path(raw_path)
    if not file_path.is_absolute():
        file_path = project_dir / file_path
    if not file_path.is_file():
        return 0

    try:
        config = load_config(project_dir)
    except ConfigError as exc:
        print(f"post-edit check: bad config, skipping: {exc}", file=sys.stderr)
        return 1

    if config is None:
        commands, timeout = default_commands(file_path, project_dir), DEFAULT_TIMEOUT
    else:
        commands = configured_commands(config, file_path, project_dir)
        timeout = int(config.get("timeout", DEFAULT_TIMEOUT))

    for argv in commands:
        try:
            proc = subprocess.run(
                argv, cwd=project_dir, capture_output=True, text=True, timeout=timeout,
                encoding="utf-8", errors="replace",
            )
        except FileNotFoundError:
            print(f"post-edit check: command not found: {argv[0]}", file=sys.stderr)
            return 1
        except subprocess.TimeoutExpired:
            print(f"post-edit check: timed out after {timeout}s: {shlex.join(argv)}", file=sys.stderr)
            return 1
        if proc.returncode != 0:
            output = trim(proc.stdout + "\n" + proc.stderr)
            print(
                f"Post-edit check failed for {file_path} (exit {proc.returncode}).\n"
                f"Command: {shlex.join(argv)}\n{output}\n"
                "Fix the problem in this file before moving on.",
                file=sys.stderr,
            )
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
