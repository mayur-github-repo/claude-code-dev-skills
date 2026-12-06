#!/usr/bin/env python3
"""Validate the plugin's manifests, skill frontmatter and hook config.

This complements `claude plugin validate`, which checks the JSON manifests, by also checking
things it does not: SKILL.md frontmatter, links between skill files, and that every script a
hook or skill points to exists and is executable.

Uses PyYAML for frontmatter when it is installed (CI installs it) and a simple key: value
parser otherwise. Exits 1 and lists every problem found.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KEBAB = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
DESCRIPTION_LIMIT = 1536  # Claude Code truncates description + when_to_use beyond this
HOOK_EVENTS = {
    "PreToolUse", "PostToolUse", "PostToolUseFailure", "UserPromptSubmit", "Notification", "Stop",
    "SubagentStart", "SubagentStop", "PreCompact", "PostCompact", "SessionStart", "SessionEnd",
    "PermissionRequest",
}
LINK = re.compile(r"\]\(([^)#\s]+)(?:#[^)]*)?\)")

errors: list[str] = []


def error(where: Path | str, message: str) -> None:
    rel = where.relative_to(ROOT) if isinstance(where, Path) else where
    errors.append(f"{rel}: {message}")


def load_json(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        error(path, "missing")
        return None
    except json.JSONDecodeError as exc:
        error(path, f"invalid JSON: {exc}")
        return None
    if not isinstance(data, dict):
        error(path, "top level must be an object")
        return None
    return data


def check_plugin() -> str | None:
    path = ROOT / ".claude-plugin" / "plugin.json"
    data = load_json(path)
    if data is None:
        return None
    name = data.get("name")
    if not isinstance(name, str) or not KEBAB.match(name):
        error(path, f"name must be kebab-case, got {name!r}")
    if isinstance(name, str) and re.match(r"^(claude|anthropic)", name):
        error(path, "name must not start with 'claude' or 'anthropic' (reserved)")
    for key in ("version", "description", "license"):
        if not isinstance(data.get(key), str) or not data[key]:
            error(path, f"'{key}' should be a non-empty string")
    if not isinstance(data.get("author"), dict) or not data["author"].get("name"):
        error(path, "author.name is required")
    return name if isinstance(name, str) else None


def check_marketplace(plugin_name: str | None) -> None:
    path = ROOT / ".claude-plugin" / "marketplace.json"
    data = load_json(path)
    if data is None:
        return
    if not isinstance(data.get("name"), str) or not KEBAB.match(data["name"]):
        error(path, "name must be kebab-case")
    if not isinstance(data.get("owner"), dict) or not data["owner"].get("name"):
        error(path, "owner.name is required")
    plugins = data.get("plugins")
    if not isinstance(plugins, list) or not plugins:
        error(path, "plugins must be a non-empty list")
        return
    for i, entry in enumerate(plugins):
        if not isinstance(entry, dict) or "name" not in entry or "source" not in entry:
            error(path, f"plugins[{i}] needs name and source")
            continue
        source = entry["source"]
        if isinstance(source, str):
            if ".." in source.split("/"):
                error(path, f"plugins[{i}].source must not contain '..'")
            elif not (ROOT / source).is_dir():
                error(path, f"plugins[{i}].source {source!r} is not a directory")
            elif os.path.normpath(source) == "." and entry["name"] != plugin_name:
                error(path, f"plugins[{i}].name {entry['name']!r} differs from plugin.json name {plugin_name!r}")


def parse_frontmatter(text: str) -> tuple[dict | None, str]:
    if not text.startswith("---\n"):
        return None, "must start with a '---' frontmatter line"
    end = text.find("\n---\n", 4)
    if end == -1:
        return None, "frontmatter is not closed with '---'"
    block = text[4:end]
    try:
        import yaml  # type: ignore

        data = yaml.safe_load(block)
        if not isinstance(data, dict):
            return None, "frontmatter must be a YAML mapping"
        return data, ""
    except ImportError:
        data = {}
        for line in block.splitlines():
            if line.strip() and not line.startswith((" ", "#")):
                key, sep, value = line.partition(":")
                if not sep:
                    return None, f"cannot parse frontmatter line: {line!r}"
                data[key.strip()] = value.strip().strip('"')
        return data, ""
    except Exception as exc:  # yaml.YAMLError and friends
        return None, f"invalid YAML frontmatter: {exc}"


def check_skills() -> None:
    skills_dir = ROOT / "skills"
    skill_files = sorted(skills_dir.glob("*/SKILL.md"))
    if not skill_files:
        error(skills_dir, "no skills found")
    for path in skill_files:
        text = path.read_text(encoding="utf-8")
        meta, problem = parse_frontmatter(text)
        if meta is None:
            error(path, problem)
            continue
        folder = path.parent.name
        if not KEBAB.match(folder) or len(folder) > 64:
            error(path, f"skill folder {folder!r} must be kebab-case and at most 64 characters")
        if meta.get("name") not in (None, folder):
            error(path, f"name {meta.get('name')!r} should match the folder name {folder!r}")
        description = str(meta.get("description") or "")
        if not description:
            error(path, "description is required so Claude knows when to use the skill")
        combined = len(description) + len(str(meta.get("when_to_use") or ""))
        if combined > DESCRIPTION_LIMIT:
            error(path, f"description + when_to_use is {combined} characters (limit {DESCRIPTION_LIMIT})")
        if len(text.splitlines()) > 500:
            error(path, "SKILL.md is over 500 lines; move reference material to separate files")
        for target in LINK.findall(text):
            if "://" in target or target.startswith("mailto:"):
                continue
            if not (path.parent / target).exists():
                error(path, f"broken link to {target}")
        for script in re.findall(r"\$\{CLAUDE_SKILL_DIR\}/([\w./-]+)", text):
            check_executable(path, path.parent / script)


def check_executable(where: Path, target: Path) -> None:
    if not target.is_file():
        error(where, f"refers to missing file {target.relative_to(ROOT)}")
    elif not os.access(target, os.X_OK):
        error(where, f"{target.relative_to(ROOT)} is not executable")


def check_hooks() -> None:
    path = ROOT / "hooks" / "hooks.json"
    if not path.exists():
        return
    data = load_json(path)
    if data is None:
        return
    hooks = data.get("hooks")
    if not isinstance(hooks, dict):
        error(path, "must wrap the event map in a top-level 'hooks' object")
        return
    for event, matchers in hooks.items():
        if event not in HOOK_EVENTS:
            error(path, f"unknown hook event {event!r}")
        if not isinstance(matchers, list):
            error(path, f"{event} must be a list")
            continue
        for group in matchers:
            for hook in group.get("hooks", []) if isinstance(group, dict) else []:
                if hook.get("type") != "command" or not hook.get("command"):
                    error(path, f"{event}: each hook needs type 'command' and a command")
                    continue
                for script in re.findall(r"\$\{CLAUDE_PLUGIN_ROOT\}\"?/([\w./-]+)", hook["command"]):
                    check_executable(path, ROOT / script)


def check_example_json() -> None:
    for path in sorted((ROOT / "examples").rglob("*.json")) if (ROOT / "examples").exists() else []:
        load_json(path)


def main() -> int:
    plugin_name = check_plugin()
    check_marketplace(plugin_name)
    check_skills()
    check_hooks()
    check_example_json()
    if errors:
        print("Validation failed:")
        for line in errors:
            print(f"  - {line}")
        return 1
    skills = len(list((ROOT / "skills").glob("*/SKILL.md")))
    print(f"OK: plugin '{plugin_name}', {skills} skills, hooks and marketplace manifest are valid.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
