---
name: defect-history-check
description: Before a commit, search the repository's own git history for past bug-fix commits that touched the files or functions in the current change, and warn when the change looks like it repeats or undoes an earlier fix. Use when the user is about to commit or open a PR, asks "has this broken before?", or wants a regression check on a risky change.
argument-hint: "[paths...] [--base <ref>] [--since '<date>']"
allowed-tools: Read Grep Bash(git log *) Bash(git show *) Bash(git diff *) Bash(git blame *) Bash(python3 "${CLAUDE_SKILL_DIR}/scripts/find_past_fixes.py" *)
---

# Defect history check

Code that was fixed once tends to break again in the same place, often because the new change
removes the guard the old fix added. This skill uses only the local git history; it does
not call any external service.

Arguments: $ARGUMENTS

## 1. Collect the history

Run the bundled script from the repository root. It looks at the staged change, or the working tree
against `HEAD` when nothing is staged:

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/find_past_fixes.py" --json $ARGUMENTS
```

Useful options: `--base origin/main` to check a whole branch, `--since "2 years ago"` to limit
history, `--keywords '<regex>'` if the team marks fixes differently (for example an issue-key
prefix such as `^BUG-\d+`), `--strict` to exit 1 when a deleted fix line is found (handy in a
pre-commit hook).

For each changed file the JSON lists:

- `fix_commits`: commits whose message matches the fix keywords, with `same_functions` (the past fix
  touched a function the current change also touches) and `reverted_lines` (lines the past fix
  added that the current change deletes).
- `fix_commit_count`: how many fix commits touched the file in total.

If the script is not available, do the same by hand: `git log --follow --format='%h %ad %s'
--date=short -- <file>` for each changed file, filter for fix-like messages, then `git show <sha> --
<file>` for the relevant ones.

## 2. Look closer at the strongest signals

In this order:

1. **Reverted lines.** Open the past fix with `git show <sha> -- <file>` and the current diff side by
   side. Decide whether the current change really removes the protection (a null check, a bounds
   check, a lock, a `finally`, a timeout) or just moves or rewrites it.
2. **Same function fixed before.** Read the past fix and its message. Ask what bug it fixed and
   whether the current change could bring it back: does the new code still handle the input that
   caused the old bug?
3. **Hot files.** A file with many fix commits is fragile. Point it out even without a direct match
   and suggest extra tests around the area.

Check the commit message, linked issue key or PR number in the past fix for a description of the
original bug, but do not try to open external trackers unless the user asks.

## 3. Report

Start with a one-line verdict:

- "No past fixes touch this change", or
- "N files have fix history; 1 likely repeat (see below)".

Then, for each real concern:

```
src/main/java/com/example/PaymentClient.java  (fixed 4 times before)
  a1b2c3d 2025-03-14 "Fix NPE when gateway returns empty body"
  The current change deletes `if (body == null) return Result.empty();` which that fix added.
  Risk: an empty gateway response throws NullPointerException again.
  Suggest: keep the guard, or add a test for the empty-body case before removing it.
```

Keep the list short. Leave out commits that only share a file with the change and show no link to
what changed. If nothing stands out, say so in one line and leave the old commits out.

Do not block or undo the user's commit yourself. The decision to commit stays with the user.
