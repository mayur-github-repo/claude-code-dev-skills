---
name: unit-test-writer
description: Write unit tests that check real behaviour for a Java class (JUnit 5, Mockito, AssertJ) or a TypeScript/JavaScript function or Angular service (Vitest or Jest). Covers normal cases, edge cases and error paths, avoids tests that only echo mocks or getters, measures coverage and does a quick mutation check to prove the tests can fail. Use when the user asks for tests, more coverage, or a test file for a class or function.
argument-hint: "<file or class/function name> [--coverage-target N]"
---

# Write unit tests that catch bugs

A good unit test fails when the behaviour it names breaks. Coverage is a side effect, not the goal.

Arguments: $ARGUMENTS

## 1. Find the target and the project's conventions

1. Locate the class or function. If the name is ambiguous, list the matches and ask.
2. Detect the stack from the build files:
   - `pom.xml` or `build.gradle(.kts)`: Java. Check for JUnit 5 (`junit-jupiter`), Mockito, AssertJ.
     If the project is still on JUnit 4, say so and ask before adding JUnit 5.
   - `package.json`: look for `vitest` or `jest` in dev dependencies and the `test` script. Angular
     projects may use Jest, Vitest or Karma with Jasmine; follow what is there.
3. Read two or three existing test files and copy their layout: package or folder, naming
   (`FooTest.java`, `foo.spec.ts`, `foo.test.ts`), assertion style, how they build test data, which
   mocking library they use. Do not introduce a new library when the project already has one that
   does the job.

## 2. Read the code and list behaviours

Read the target and what it calls. Write down, as a short list, the behaviours worth testing:

- The main success path for each public method or exported function.
- Each branch: every `if`, `switch` case, early return and loop exit.
- Boundaries: empty input, one element, maximum size, zero, negative numbers, null or `undefined`
  where the signature allows it.
- Error paths: each exception thrown or rejected promise, and what state is left behind.
- Interactions that are the point of the method, such as "saves the order" or "publishes an event".

Show this list to the user before writing more than one or two tests if the class is large.

## 3. Write the tests

Rules that keep tests honest:

- **Assert on outcomes.** Check returned values, thrown exceptions, state changes or the arguments
  passed to a collaborator. A bare "was called" check is rarely enough on its own.
- **Do not test the mock.** A test that stubs `repo.find()` to return X and then asserts the result
  is X proves nothing unless the code under test transforms X.
- **Skip trivial code.** No tests for plain getters, setters, constructors that only assign fields,
  Lombok output, or framework wiring.
- **Mock only at boundaries.** Mock I/O, clocks, randomness, HTTP and databases. Use real value
  objects and real pure helpers.
- **One behaviour per test**, named after it: `returnsEmptyListWhenNoOrdersMatch`,
  `it('rejects when the token has expired')`.
- **Arrange, act, assert** with a blank line between each part. Keep test data close to the test.
- **Deterministic.** Inject or fake the clock, seed randomness, no real network, no sleeps.
  Use fake timers (`vi.useFakeTimers()`, `jest.useFakeTimers()`) for timeouts.

Java specifics: `@ExtendWith(MockitoExtension.class)`, `@ParameterizedTest` with `@CsvSource` or
`@MethodSource` for input tables, `assertThatThrownBy(...)` or `assertThrows(...)` for exceptions,
`ArgumentCaptor` to check what was passed to a collaborator.

TypeScript specifics: `describe`/`it`, `it.each` for input tables, `await expect(p).rejects.toThrow()`
for async errors, `vi.fn()` or `jest.fn()` for collaborators. For Angular services use `TestBed`
only when dependency injection matters; a plain `new Service(fakeDep)` is often simpler.

See [examples.md](examples.md) for a weak test next to a strong one in each language.

## 4. Run and measure

1. Run only the new test file first, then the module's suite:
   - Maven: `mvn -q test -Dtest=FooTest`
   - Gradle: `./gradlew test --tests '*FooTest'`
   - Vitest: `npx vitest run path/to/foo.test.ts`
   - Jest: `npx jest path/to/foo.test.ts`
2. Fix tests that fail because the test is wrong. If a test fails because the code looks wrong,
   do not change the code; report it as a possible bug with the failing input.
3. Measure coverage for the target if the tooling is there:
   - JaCoCo: `mvn test jacoco:report` then read `target/site/jacoco/index.html` or `jacoco.csv`
     (Gradle: `./gradlew test jacocoTestReport`).
   - Vitest: `npx vitest run --coverage` (needs `@vitest/coverage-v8`).
   - Jest: `npx jest --coverage path/to/foo.test.ts`.
   If coverage tooling is missing, say so and offer to add it. Do not add it without asking.
4. Report line and branch coverage for the target file, and name any branches still uncovered with
   the reason (unreachable, needs an integration test, not worth it).

## 5. Quick mutation check

Coverage shows code ran, not that a test would notice a bug. Do a short manual mutation pass:

1. Pick three to five meaningful spots in the target: a comparison, a boundary, a boolean
   condition, a returned value, a call whose effect is asserted.
2. For each, make one small change (`<` to `<=`, negate a condition, return early, drop the call),
   run the new tests, and record whether at least one test failed.
3. **Revert every mutation immediately** and confirm with `git diff` that the source file is back
   to its original content before moving on.
4. If a mutation survives, add or tighten a test so it would fail, then repeat that mutation once.

Report the results as a small table: location, mutation, killed or survived. If the project already
has PIT (`pitest-maven`) or Stryker set up, mention that a full run is available and how to start it.

## 6. Final report

- Test file(s) written, number of tests, and the run command with its result.
- Coverage for the target before and after, if measured.
- Mutation check table.
- Possible bugs found in the code under test, each with the input that exposes it.
