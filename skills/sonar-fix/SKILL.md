---
name: sonar-fix
description: Fix SonarQube issues safely, one rule at a time, without changing behaviour. Takes a rule key (such as java:S2095), an issue list exported from the SonarQube web API or scanner, or a pasted report, then fixes each issue, runs the tests after each rule and stops to ask when a fix needs a human decision. Use when the user asks to fix Sonar findings, clean up code smells reported by SonarQube, or lower a project's issue count.
argument-hint: "<rule-key | issues.json | file> [project-key]"
---

# Fix SonarQube issues safely

Goal: remove reported issues without changing what the code does. A fix that silences the rule but
changes behaviour is worse than leaving the issue open.

Arguments: $ARGUMENTS

## 1. Get the issue list

Use what the user gave you, in this order:

1. **A JSON file or pasted JSON** from `api/issues/search`: read `issues[].rule`, `component`,
   `line`, `message` and `textRange`.
2. **A rule key** such as `java:S2095` or `typescript:S1854`: fetch the open issues for that rule if
   the user has given a server URL and a token in the environment (see
   [sonar-api.md](sonar-api.md)). Never ask the user to paste a token into the chat, and never echo
   one back. If there is no server access, search the code yourself for the pattern the rule
   describes and tell the user the list is your own search, not Sonar's.
3. **A pasted report or screenshot text**: parse file, line, rule and message from it.

Before changing anything, print a short table grouped by rule: rule key, rule name, count, files.
Ask which rules to fix if there are more than three, unless the user already said.

## 2. Understand the rule

For each rule, read its description (`api/rules/show?key=<rule>` if there is server access,
otherwise your own knowledge of the rule) and state in one or two sentences what the rule wants and
why. If you are not sure what a rule key means, say so and ask instead of guessing.

## 3. Fix one rule at a time

For each rule, in the order the user chose:

1. Check that the test suite passes before you start. If it already fails, stop and tell the user;
   you cannot prove a fix is safe against a red baseline.
2. Fix every issue for that rule. Keep each fix as small as possible and touch only the reported
   lines and what they need.
3. Run the tests that cover the changed files (or the full suite if it is fast). Use the project's
   own command: `mvn -q test`, `./gradlew test`, `npm test`, `npx vitest run`, `pytest` and so on.
4. If the tests pass, report the rule as done with the list of `file:line` changes. If they fail,
   revert that rule's changes, report the failure and move to the next rule.

Do not mix rules in one step. It keeps each change reviewable and makes a failing test easy to
trace.

## 4. Behaviour-preserving patterns

Use the safe form of each common fix. A few examples:

| Rule (Java key) | Safe fix | Watch out for |
| --- | --- | --- |
| S2095 resources should be closed | try-with-resources | the resource is returned or stored, so the caller owns it; then the fix belongs in the caller |
| S1854 / S1481 unused assignment or variable | delete it | the right-hand side has side effects (a method call); keep the call, drop the variable |
| S1192 duplicated string literals | private constant | literals that only look the same but mean different things |
| S3776 cognitive complexity | extract methods with the same logic, early returns | do not reorder conditions that have side effects or short-circuit on purpose |
| S1172 unused parameter | remove only from private methods | public or overridden methods, framework callbacks, reflection |
| S2259 null dereference | add the guard the code clearly intended | if you cannot tell what should happen for null, ask |
| S112 generic exception thrown | throw a specific exception | callers that catch the generic type still need to catch the new one |
| S1166 / S2139 exception handling | log or rethrow with the cause attached | do not change which exceptions escape the method |

TypeScript and JavaScript rules follow the same idea: for unused imports and variables delete them,
for `any` types add the narrowest type that compiles, for cognitive complexity extract functions.

## 5. When to stop and ask

Stop and ask the user instead of fixing when:

- The fix changes a public API, a serialized form (JSON field, database column), a log format that
  something parses, or an exception type callers catch.
- The rule flags something that might be intentional, such as an empty `catch` with a comment, a
  deliberate `==` on enums, or a constructor kept for a framework.
- The issue looks like a false positive. Explain why and suggest marking it "won't fix" or "false
  positive" in SonarQube with a reason. Do not bend the code to satisfy a wrong finding.
- A security hotspot needs a judgement about the threat model.
- The fix needs a design change, for example splitting a class to fix S1200 (too many dependencies).

## 6. Report

End with:

- Rules fixed, with counts, and the test command you ran with its result.
- Rules skipped or reverted, each with the reason.
- Issues left for a human decision, each with `file:line` and the question to answer.
- A reminder that the counts drop in SonarQube only after the next analysis runs.
