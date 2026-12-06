---
name: code-review
description: Review the current git diff for correctness bugs (null handling, resource leaks, off-by-one, error paths, concurrency, basic security) and report each finding with file:line and a concrete failure scenario. Use when the user asks to review their changes, check a diff before commit or PR, or look for bugs in what they just wrote. Skips style nits unless asked.
argument-hint: "[base-ref | file paths] [--style]"
allowed-tools: Read Grep Glob Bash(git diff *) Bash(git status *) Bash(git log *) Bash(git show *) Bash(git merge-base *) Bash(git rev-parse *)
---

# Code review for correctness

Review a change the way a careful senior engineer would before approving it: look for code that will
behave wrongly at runtime. Do not rewrite the code and do not comment on formatting, naming or taste
unless the user passed `--style` or asked for it.

Arguments: $ARGUMENTS

## 1. Work out what to review

Pick the first that applies:

1. The user gave file paths: review the uncommitted and committed-on-branch changes to those files.
2. The user gave a ref (branch, tag or commit): diff `git merge-base <ref> HEAD` against the working tree.
3. There are staged or unstaged changes: review `git diff HEAD` (staged and unstaged together).
4. The working tree is clean: review the current branch against its upstream or the default branch
   (`git merge-base origin/HEAD HEAD`, falling back to `main` or `master`).

Say in one line which diff you reviewed, for example "Reviewed `git diff HEAD` (4 files, +120/-35)".
If the diff is empty, say so and stop.

## 2. Read enough context

A diff hunk alone hides most bugs. For each changed hunk, read the whole enclosing function and the
callers or callees that the change affects. Check how a changed method is used elsewhere with Grep
before saying a change is safe. Read the tests that cover the changed code, if any.

## 3. Go through the checklist

Work through [checklist.md](checklist.md) for every changed function. The short version:

- Null and empty values: dereference of a value that can be null, `Optional.get()` without a check,
  empty collection or string treated as present, `undefined` vs `null` in TypeScript, missing default
  in a `switch`.
- Resources: streams, readers, connections, locks, temp files or subscriptions opened and not
  closed on every path, including the exception path.
- Boundaries: off-by-one in loops, slices and pagination; `<` vs `<=`; inclusive vs exclusive
  ranges; integer overflow; empty input; single-element input.
- Error paths: swallowed exceptions, catch blocks that log and continue with bad state, a
  `finally` that hides the original error, missing rollback, retries without a limit, error codes
  ignored.
- Concurrency: shared mutable state without synchronization, check-then-act races, non-thread-safe
  types (`SimpleDateFormat`, `HashMap`) shared across threads, unawaited promises, `async` callbacks
  inside `forEach`.
- Security basics: string-built SQL or shell commands, unescaped output into HTML, path traversal
  from user input, secrets in code or logs, disabled TLS checks, missing authorization on a new
  endpoint.
- Behaviour change: a changed default, a changed return value for an edge case, or a removed
  check that callers relied on.

## 4. Check each candidate before reporting it

For every possible finding, try to prove it wrong first:

- Is there a guard earlier in the call chain that makes the bad input impossible?
- Does the framework already handle it (for example try-with-resources, Spring transaction rollback,
  Angular `async` pipe unsubscribing)?
- Can you name concrete input or state that triggers it?

Drop it if you cannot describe a concrete failure. If it depends on something you could not see,
such as a caller outside the repo, label it plausible. Label it confirmed only when you traced the
failing path yourself.

## 5. Report

Lead with a one-line verdict ("2 bugs found, 1 plausible" or "No correctness problems found"), then
list findings, most severe first:

```
1. [confirmed] src/main/java/com/example/OrderService.java:88
   Problem: `findCustomer()` returns null for a deleted customer and the result is dereferenced.
   Failure scenario: cancel an order whose customer was soft-deleted -> NullPointerException, HTTP 500.
   Fix: return early or throw a domain exception when the customer is missing.
```

Each finding has: confidence, `path:line`, the problem in one sentence, a failure scenario with the
input or state that triggers it, and a short fix suggestion. Keep the fix to a sentence or a few
lines of code.

After the findings, add at most three lines of "Not checked" if part of the diff was out of reach
(generated files, binary files, code you could not read).

Do not edit files during the review. If the user then asks you to fix the findings, fix one at a time
and run the relevant tests after each.
