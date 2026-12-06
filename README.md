# dev-skills: a Claude Code plugin for everyday code quality work

[![validate](https://github.com/mayur-github-repo/claude-code-dev-skills/actions/workflows/validate.yml/badge.svg)](https://github.com/mayur-github-repo/claude-code-dev-skills/actions/workflows/validate.yml)

Four skills and one hook for [Claude Code](https://code.claude.com/docs) that cover the checks I
run on most changes: review the diff for real bugs, clear SonarQube findings without changing
behaviour, write unit tests that can actually fail, and look at the repository's own bug history
before committing. The hook runs a fast check on every file Claude edits and hands any error
straight back to Claude.

The skills are written for Java (Maven or Gradle, JUnit 5) and TypeScript/JavaScript (Angular,
Vitest or Jest) projects, but most of the guidance carries over to other languages.

| Component | Type | Invoke as | What it does |
| --- | --- | --- | --- |
| `code-review` | skill | `/dev-skills:code-review` | Reviews the current diff for correctness bugs and reports each one with `file:line` and a failure scenario |
| `sonar-fix` | skill | `/dev-skills:sonar-fix` | Fixes SonarQube issues one rule at a time, running the tests after each rule |
| `unit-test-writer` | skill | `/dev-skills:unit-test-writer` | Writes JUnit 5 or Vitest/Jest tests, measures coverage and runs a quick mutation check |
| `defect-history-check` | skill | `/dev-skills:defect-history-check` | Finds past bug-fix commits on the files you changed and warns when a change undoes one |
| post-edit check | `PostToolUse` hook | runs on its own | After each Write or Edit, runs a syntax check or your linter on that file |

Claude also picks a skill on its own when your request matches its description, so "review my
changes" or "write tests for OrderService" works without the slash command.

## Requirements

- Claude Code with plugin support (built and tested with 2.1.206).
- `git` and `python3` (3.10 or later) on your `PATH`. The hook and the history script use only the
  Python standard library.
- For the skills to run tests: your project's own build tool (`mvn`, `gradle`, `npm`, `npx`).

## Install

From GitHub, inside a Claude Code session:

```text
/plugin marketplace add mayur-github-repo/claude-code-dev-skills
/plugin install dev-skills@mayur-borse-dev-skills
```

Or from your shell:

```bash
claude plugin marketplace add mayur-github-repo/claude-code-dev-skills
```

```bash
claude plugin install dev-skills@mayur-borse-dev-skills
```

From a local clone (useful while you change the skills):

```bash
git clone https://github.com/mayur-github-repo/claude-code-dev-skills.git
```

```bash
claude plugin marketplace add ./claude-code-dev-skills
```

```bash
claude plugin install dev-skills@mayur-borse-dev-skills
```

To try it for one session without installing anything:

```bash
claude --plugin-dir ./claude-code-dev-skills
```

Check that it loaded with `claude plugin details dev-skills`; the component inventory lists the
four skills and the hook. After editing a local copy, run `/reload-plugins` in the session.

## The skills

### code-review

Reviews the change you are about to commit and looks only for code that will misbehave at run
time: null handling, unclosed resources, off-by-one and boundary errors, error paths that swallow
or hide failures, races, and basic security problems such as string-built SQL. Each candidate is
checked against the surrounding code before it is reported, and anything without a concrete
failure scenario is dropped. It does not comment on style unless you pass `--style`.

With no arguments it reviews staged plus unstaged changes, or the branch against its upstream when
the tree is clean. Pass a ref (`/dev-skills:code-review origin/main`) or file paths to narrow it.
The full checklist is in [skills/code-review/checklist.md](skills/code-review/checklist.md).

Example:

```text
> /dev-skills:code-review

Reviewed `git diff HEAD` (3 files, +84/-12). 1 bug found, 1 plausible.

1. [confirmed] src/main/java/com/example/report/CsvExporter.java:57
   Problem: the BufferedWriter is closed inside the try block, so it leaks when writeRow throws.
   Failure scenario: a row with a value that fails formatting -> IOException, file handle stays
   open until GC; on Windows the temp file cannot be deleted.
   Fix: use try-with-resources for the writer.

2. [plausible] src/app/orders/order-list.component.ts:41
   Problem: the subscription to orders$ is never unsubscribed.
   Failure scenario: navigating back and forth adds a new subscription each time and the list
   reloads N times. Plausible because a parent component may complete the stream.
   Fix: use the async pipe or takeUntilDestroyed().
```

### sonar-fix

Takes a rule key (`java:S2095`), a JSON file from the SonarQube `api/issues/search` endpoint, or a
pasted report. It groups the issues by rule, explains what each rule wants, then fixes one rule at
a time: check the tests are green, fix every issue for that rule, run the tests, and revert the
rule's changes if anything fails. It stops and asks instead of fixing when a change would touch a
public API, a serialized format or an exception type callers catch, or when the finding looks like
a false positive.

If `SONAR_HOST_URL` and `SONAR_TOKEN` are set in your environment it can fetch issues and rule
descriptions itself; the calls it uses are listed in
[skills/sonar-fix/sonar-api.md](skills/sonar-fix/sonar-api.md). The token is read from the
environment and never written to a file or printed.

Example:

```text
> /dev-skills:sonar-fix java:S2095 billing-service

Found 6 open issues for java:S2095 (resources should be closed) in 4 files.
Baseline: mvn -q test passes (212 tests).

Fixed 5 of 6:
  InvoiceReader.java:33, 71      FileInputStream -> try-with-resources
  LedgerDao.java:118             PreparedStatement and ResultSet -> try-with-resources
  CsvImport.java:45, 90          BufferedReader -> try-with-resources
mvn -q test: passes (212 tests).

Left for you:
  ConnectionFactory.java:52  The method returns the Connection to its caller, so closing it here
  would break every caller. The fix belongs in the callers, or mark this issue as "won't fix".

Counts in SonarQube drop after the next analysis.
```

### unit-test-writer

Writes tests for a class, function or Angular service using the framework and style the project
already has. It lists the behaviours worth testing first (main path, each branch, boundaries,
error paths), then writes one test per behaviour with assertions on outcomes. It does not write
tests for getters, setters or framework wiring, and it avoids tests that only check a mock returns
what it was told to.

After the tests pass it measures coverage (JaCoCo, `vitest --coverage` or `jest --coverage`) and
runs a short manual mutation check: it changes a comparison or condition in the code, confirms a
test fails, and puts the code back. A mutation that survives leads to a stronger test. Weak and
strong test examples for both languages are in
[skills/unit-test-writer/examples.md](skills/unit-test-writer/examples.md).

Example:

```text
> write tests for DiscountService

Stack: Maven, JUnit 5, Mockito, AssertJ (following the existing tests in src/test/java).
Behaviours: rate by tier above threshold, zero below threshold, exact threshold, missing customer.

Wrote src/test/java/com/example/pricing/DiscountServiceTest.java (5 tests).
mvn -q test -Dtest=DiscountServiceTest: 5 passed.
Coverage for DiscountService: lines 100%, branches 100% (was 0%).

Mutation check:
  line 14  `< 0` -> `<= 0`        killed (appliesRateByTierFromThreshold[1])
  line 17  premium rate 0.10 -> 0.05   killed
  line 11  orElseThrow -> orElse(null) killed (throwsWhenCustomerIsMissing)
```

### defect-history-check

Looks through your repository's own git log for commits that fixed bugs in the files you are
changing. For each one it reports whether the old fix touched the same function, and whether your
change deletes a line that the old fix added, which is the most common way a bug comes back. It
uses only local git history.

The work is done by
[skills/defect-history-check/scripts/find_past_fixes.py](skills/defect-history-check/scripts/find_past_fixes.py),
which you can also run on its own or from a git pre-commit hook:

```bash
python3 skills/defect-history-check/scripts/find_past_fixes.py --strict
```

Options: `--base origin/main` to check a whole branch, `--since "2 years ago"`, `--keywords` to
change what counts as a fix commit (the default matches words such as fix, bug, hotfix,
regression, revert, crash, NPE, leak), `--json` for machine-readable output, and `--strict` to exit
1 when a deleted fix line is found.

Example:

```text
> /dev-skills:defect-history-check

1 of 3 changed files has fix history; 1 likely repeat.

src/main/java/com/example/PaymentClient.java  (fixed 4 times before)
  a1b2c3d 2025-03-14 "Fix NPE when gateway returns empty body"
  Your change deletes `if (body == null) return Result.empty();`, which that fix added,
  in the same method (charge).
  Risk: an empty gateway response throws NullPointerException again.
  Suggest: keep the guard, or add a test for the empty body before removing it.
```

## The post-edit check hook

[hooks/hooks.json](hooks/hooks.json) registers a `PostToolUse` hook on `Write`, `Edit` and
`MultiEdit`. It runs [hooks/scripts/post_edit_check.py](hooks/scripts/post_edit_check.py), which
reads the edited file's path from the hook input and runs a check on that one file. If the check
fails, the script exits with code 2 and prints the check output to stderr; Claude Code passes that
to Claude, which usually fixes the file on its next step. The edit itself is never blocked or
undone.

Without configuration it runs cheap syntax checks:

| Files | Check |
| --- | --- |
| `*.json` | parses with Python's `json` module |
| `*.py` | `python -m py_compile` |
| `*.sh`, `*.bash` | `bash -n` |
| `*.js`, `*.ts` and variants | the project's own ESLint, only when `node_modules/.bin/eslint` exists |

Other files are skipped. A check command that is missing or times out is reported as a non-blocking
error (exit 1), so a broken setup never traps Claude in a loop.

## Customising

### Your own post-edit checks

Add `.claude/post-edit-checks.json` to your project. When the file exists it replaces the built-in
checks. Each entry has a `glob` (matched against the file name, or against the path from the
project root when it contains `/`) and a `command`, given as a list of arguments. `{file}` is
replaced with the edited file's absolute path. Commands run without a shell, from the project
root.

```json
{
  "timeout": 90,
  "checks": [
    { "glob": "*.ts", "command": ["npx", "--no-install", "eslint", "{file}"] },
    { "glob": "*.html", "command": ["npx", "--no-install", "prettier", "--check", "{file}"] },
    { "glob": "src/main/java/**/*.java", "command": ["mvn", "-q", "-o", "compile"] }
  ]
}
```

A copy is in [examples/post-edit-checks.json](examples/post-edit-checks.json). Keep the commands
fast: the hook runs after every edit. Running the whole test suite here slows every step, so use
the unit-test-writer skill or your CI for that.

To turn the hook off for a session, start Claude Code with `DEV_SKILLS_POST_EDIT_CHECK=off` in the
environment. To turn it off for good, disable the plugin or remove the hook from
`hooks/hooks.json` in your copy.

### Changing the skills

Each skill is a Markdown file under `skills/<name>/SKILL.md`. Fork the repository and edit them:

- Change `description` in the frontmatter to change when Claude picks the skill on its own. Add
  `disable-model-invocation: true` if you only want it to run when you type the slash command.
- Add your team's rules to [skills/code-review/checklist.md](skills/code-review/checklist.md), for
  example "every new REST endpoint has a `@PreAuthorize`".
- Add rows to the safe-fix table in [skills/sonar-fix/SKILL.md](skills/sonar-fix/SKILL.md) for the
  rules your projects hit most often.
- Set the fix keywords for the history check to match your commit convention, for example an issue
  key prefix: `--keywords '^(BUG|DEF)-\d+'`.

Then point Claude Code at your fork with `claude plugin marketplace add <your-user>/<your-repo>`.

## Development

```text
.claude-plugin/
  plugin.json            plugin manifest
  marketplace.json       single-plugin marketplace, source "./"
skills/<name>/SKILL.md   one folder per skill, with supporting files next to it
hooks/hooks.json         hook registration
hooks/scripts/           hook script
hooks/self-test.sh       runs every test under tests/
scripts/validate_manifests.py   frontmatter, link and hook checks
tests/                   unittest suites for the hook and the history script
```

Run the same checks as CI:

```bash
claude plugin validate --strict .
```

```bash
python3 scripts/validate_manifests.py
```

```bash
hooks/self-test.sh
```

The GitHub Actions workflow in [.github/workflows/validate.yml](.github/workflows/validate.yml) runs
YAML lint, a JSON syntax check, `validate_manifests.py` and the self-test on Python 3.10 and 3.14,
and `claude plugin validate --strict` with the published Claude Code CLI.

## License

[MIT](LICENSE)
