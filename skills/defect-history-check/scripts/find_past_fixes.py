#!/usr/bin/env python3
"""Find past bug-fix commits that touched the files (and functions) in the current change.

Reads only the local git history. Prints a text report, or JSON with --json.

Signals reported for each changed file:
  * past fix commits that touched the file (subject or body matches the fix keywords)
  * whether a past fix touched the same function, using git's hunk-header function context
  * lines the current change deletes that a past fix commit added (a likely regression)

Exit code is 0 unless --strict is given and a deleted fix line was found (then 1),
or git itself fails (then 2).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import asdict, dataclass, field

DEFAULT_KEYWORDS = (
    r"\b(fix(e[sd])?|bug(fix)?|hotfix|regression|revert(ed)?|defect|crash(es|ed)?|"
    r"npe|null ?pointer|leak(s|ed)?|race condition|deadlock|broken)\b"
)
HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@ ?(.*)$")
MIN_LINE_LEN = 12  # ignore short lines such as "}" or "return;" when matching deleted fix lines
RS, US = "\x1e", "\x1f"
ATTRIBUTES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "diff-drivers.gitattributes")


@dataclass
class FileDiff:
    path: str
    functions: set[str] = field(default_factory=set)
    removed: list[str] = field(default_factory=list)
    added: list[str] = field(default_factory=list)


@dataclass
class FixCommit:
    sha: str
    date: str
    author: str
    subject: str
    same_functions: list[str] = field(default_factory=list)
    reverted_lines: list[str] = field(default_factory=list)


def git(args: list[str], cwd: str | None = None, check: bool = True) -> str:
    extra = ["-c", f"core.attributesFile={ATTRIBUTES}"] if os.path.exists(ATTRIBUTES) else []
    proc = subprocess.run(
        ["git", *extra, *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    if check and proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout


def has_head(cwd: str | None) -> bool:
    proc = subprocess.run(["git", "rev-parse", "--verify", "-q", "HEAD"], cwd=cwd, capture_output=True)
    return proc.returncode == 0


def normalise_function(context: str) -> str:
    """Reduce a hunk-header context such as 'public void save(Order o) {' to 'save'."""
    match = re.search(r"([A-Za-z_$][\w$]*)\s*\(", context)
    if match:
        return match.group(1)
    return context.strip()[:60]


def parse_diff(text: str) -> dict[str, FileDiff]:
    """Parse unified diff text (any -U) into per-file function names, removed and added lines."""
    files: dict[str, FileDiff] = {}
    current: FileDiff | None = None
    in_header = False
    for line in text.splitlines():
        if line.startswith("diff --git "):
            current, in_header = None, True
        elif in_header and line.startswith(("--- ", "+++ ")):
            name = line[4:].strip()
            if name != "/dev/null":
                path = name[2:] if name[:2] in ("a/", "b/") else name
                current = files.setdefault(path, FileDiff(path))
        elif line.startswith("@@"):
            in_header = False
            match = HUNK_RE.match(line)
            if current is not None and match and match.group(5).strip():
                current.functions.add(normalise_function(match.group(5)))
        elif current is not None and not in_header:
            if line.startswith("-"):
                current.removed.append(line[1:])
            elif line.startswith("+"):
                current.added.append(line[1:])
    return files


def significant(lines: list[str]) -> set[str]:
    """Stripped lines long enough to be a meaningful match (skips '}' or 'return;')."""
    return {line.strip() for line in lines if len(line.strip()) >= MIN_LINE_LEN}


def current_diff(args: argparse.Namespace, cwd: str | None) -> str:
    base = ["diff", "-U0", "--no-color", "--no-ext-diff"]
    paths = ["--", *args.files] if args.files else []
    if args.base:
        return git([*base, args.base, *paths], cwd)
    staged = git([*base, "--cached", *paths], cwd)
    if staged.strip() or not has_head(cwd):
        return staged
    return git([*base, "HEAD", *paths], cwd)


def fix_commits_for(path: str, keywords: re.Pattern[str], limit: int, since: str | None, cwd: str | None):
    fmt = f"%H{US}%ad{US}%an{US}%s{US}%b{RS}"
    cmd = ["log", "--follow", f"--max-count={limit}", "--date=short", f"--format={fmt}"]
    if since:
        cmd.append(f"--since={since}")
    out = git([*cmd, "--", path], cwd, check=False)
    for record in out.split(RS):
        record = record.strip("\n")
        if not record:
            continue
        sha, date, author, subject, body = (record.split(US) + [""] * 5)[:5]
        if keywords.search(subject) or keywords.search(body):
            yield FixCommit(sha=sha, date=date, author=author, subject=subject)


def analyse(args: argparse.Namespace, cwd: str | None = None) -> dict:
    keywords = re.compile(args.keywords, re.IGNORECASE)
    diff = parse_diff(current_diff(args, cwd))
    report: dict = {"files": [], "regression_risk": False}
    for path, fdiff in sorted(diff.items()):
        removed = significant(fdiff.removed)
        commits = []
        for commit in fix_commits_for(path, keywords, args.max_commits, args.since, cwd):
            shown = git(["show", "-U0", "--no-color", "--no-ext-diff", "--format=", commit.sha, "--", path], cwd, check=False)
            past = parse_diff(shown)
            past_functions = set().union(*(f.functions for f in past.values())) if past else set()
            commit.same_functions = sorted(fdiff.functions & past_functions)
            past_added = significant([line for f in past.values() for line in f.added])
            commit.reverted_lines = sorted(removed & past_added)
            if commit.reverted_lines:
                report["regression_risk"] = True
            commits.append(commit)
        commits.sort(key=lambda c: (not c.reverted_lines, not c.same_functions))
        report["files"].append(
            {
                "path": path,
                "changed_functions": sorted(fdiff.functions),
                "fix_commits": [asdict(c) for c in commits[: args.show]],
                "fix_commit_count": len(commits),
            }
        )
    return report


def print_text(report: dict) -> None:
    if not report["files"]:
        print("No changed files found (nothing staged and no difference from HEAD).")
        return
    for entry in report["files"]:
        count = entry["fix_commit_count"]
        print(f"{entry['path']}: {count} past fix commit(s)")
        if entry["changed_functions"]:
            print(f"  changed functions: {', '.join(entry['changed_functions'])}")
        for c in entry["fix_commits"]:
            print(f"  {c['sha'][:10]} {c['date']} {c['author']}: {c['subject']}")
            if c["same_functions"]:
                print(f"    same function fixed before: {', '.join(c['same_functions'])}")
            for line in c["reverted_lines"]:
                print(f"    WARNING: this change deletes a line that fix added: {line}")
        if count > len(entry["fix_commits"]):
            print(f"  ... {count - len(entry['fix_commits'])} more")
    if report["regression_risk"]:
        print("\nPossible regression: the change removes lines added by an earlier bug fix.")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("files", nargs="*", help="limit to these paths (default: all changed files)")
    p.add_argument("--base", help="compare the working tree with this ref instead of the staged change")
    p.add_argument("--since", help="only look at history newer than this, e.g. '2 years ago'")
    p.add_argument("--max-commits", type=int, default=300, help="history depth per file (default 300)")
    p.add_argument("--show", type=int, default=5, help="fix commits to list per file (default 5)")
    p.add_argument("--keywords", default=DEFAULT_KEYWORDS, help="regex that marks a commit as a fix")
    p.add_argument("--json", action="store_true", help="print JSON instead of text")
    p.add_argument("--strict", action="store_true", help="exit 1 when a deleted fix line is found")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        report = analyse(args)
    except RuntimeError as exc:
        print(exc, file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print_text(report)
    return 1 if args.strict and report["regression_risk"] else 0


if __name__ == "__main__":
    sys.exit(main())
