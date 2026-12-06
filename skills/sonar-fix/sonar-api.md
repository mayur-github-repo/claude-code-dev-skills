# SonarQube web API notes

These calls work on SonarQube Server and SonarQube Cloud. Use them only when the user has set the
server URL and token in their environment. Read the token from an environment variable; never print
it, never put it in a URL, and never write it to a file in the repo.

Suggested variables (the user picks the names; these are the common ones the scanner also reads):

```bash
export SONAR_HOST_URL="https://sonar.example.com"
export SONAR_TOKEN="..."   # a user token with Browse permission on the project
```

## Authentication

Send the token as a bearer token:

```bash
curl -sf -H "Authorization: Bearer $SONAR_TOKEN" "$SONAR_HOST_URL/api/..."
```

Older servers that do not accept bearer tokens take the token as the basic-auth user name with an
empty password: `curl -sf -u "$SONAR_TOKEN:" ...`.

## Open issues for one rule in one project

```bash
curl -sf -H "Authorization: Bearer $SONAR_TOKEN" \
  "$SONAR_HOST_URL/api/issues/search?componentKeys=$PROJECT_KEY&rules=java:S2095&resolved=false&ps=500&p=1"
```

- `ps` is the page size (max 500). Read `paging.total` and request more pages with `p=2`, `p=3` if
  needed. The API stops at 10,000 results; narrow the query by rule or directory if you hit it.
- Add `branch=<name>` or `pullRequest=<id>` to look at a branch or pull request analysis.
- Add `files=<path>` or `directories=<path>` to narrow to part of the project.

Useful fields per issue: `rule`, `component` (`<projectKey>:<path>`), `line`, `textRange`,
`message`, `severity` or `impacts`, `type`.

Turn the list into `path:line rule message` lines with `jq`:

```bash
jq -r '.issues[] | "\(.component | sub("^[^:]+:"; "")):\(.line // 0) \(.rule) \(.message)"' issues.json
```

## Rule description

```bash
curl -sf -H "Authorization: Bearer $SONAR_TOKEN" "$SONAR_HOST_URL/api/rules/show?key=java:S2095"
```

The description is in `rule.descriptionSections` on recent versions and `rule.htmlDesc` on older
ones.

## Count issues by rule

```bash
curl -sf -H "Authorization: Bearer $SONAR_TOKEN" \
  "$SONAR_HOST_URL/api/issues/search?componentKeys=$PROJECT_KEY&resolved=false&facets=rules&ps=1"
```

`facets[0].values` holds `{ "val": "<rule key>", "count": N }` pairs, which is a quick way to pick
which rule to fix first.

## Without server access

If the user only has scanner output or an exported report, ask them to save it to a file in the
working directory and read it from there. A local scan with SonarLint or the SonarQube for IDE
extension also lists rule keys and lines that you can work from.
