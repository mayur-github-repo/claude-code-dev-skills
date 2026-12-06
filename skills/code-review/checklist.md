# Correctness checklist

Use this list for every changed function. Each item is a question with a short example of what a hit
looks like. Language notes cover Java, TypeScript/JavaScript and Python because those are the most
common in the projects this plugin targets; the same questions apply elsewhere.

## Null, empty and missing values

- Can any value used here be null, `undefined`, `None` or empty? Where does it come from?
  - Java: map `get()` on a missing key, `Optional.get()` without `isPresent()`, JPA `find()` results,
    fields set only in some constructors, values from `@Value` with no default.
  - TypeScript: optional chaining on one access but not the next (`a?.b.c`), `!` non-null assertions
    on data from an API, array `find()` results, `Number(x)` giving `NaN`.
- Is an empty collection or empty string handled the same as a missing one when it should not be,
  or the other way round?
- Does a `switch` or `if/else if` chain have a path for unexpected values (new enum constant, unknown
  status string)?
- Is `equals` called on a value that might be null (`status.equals("DONE")` instead of
  `"DONE".equals(status)`)?

## Resources and cleanup

- Is every stream, reader, writer, socket, JDBC connection, statement and result set closed on all
  paths? Java: prefer try-with-resources. A close in the `try` block instead of `finally` leaks on
  exception.
- Are locks released in `finally`?
- Are temp files and directories removed, including when the operation fails?
- TypeScript/Angular: are RxJS subscriptions, event listeners, intervals and timeouts cleaned up
  (`takeUntil`, `ngOnDestroy`, `AbortController`)?
- Is an `ExecutorService` shut down?

## Boundaries and arithmetic

- Loop bounds: `<` vs `<=`, starting at 0 vs 1, last element skipped or read past the end.
- `substring`, `slice`, `subList`: is the end index exclusive as the code assumes?
- Pagination: is the last page fetched? Is the first item of each page duplicated or skipped?
- Integer overflow in sums, multiplications and `int` casts of `long` values; `Math.abs(Integer.MIN_VALUE)`.
- Division by zero, including averages over empty input.
- Floating point used for money.
- Date and time: time zone assumed, end-of-month, daylight saving, `Date` month index starting at 0
  in JavaScript.

## Error paths

- Is an exception caught and ignored, or logged and then processing continues with half-built state?
- Does a `catch` turn a specific error into a generic one that callers cannot act on?
- Does a `finally` or a cleanup step throw and hide the original exception?
- Is a transaction rolled back on failure? In Spring, checked exceptions do not roll back by default.
- Are retries bounded and is the operation safe to repeat (idempotent)?
- Are return codes, `Promise` rejections and `Result` values checked?
- Is a partial write possible (file half written, two tables updated but not the third)?

## Concurrency

- Is mutable state shared between threads, requests or async tasks? Is access synchronized or the
  type thread-safe?
- Check-then-act races: `if (!map.containsKey(k)) map.put(k, v)` on a shared map, "file exists then
  open", "row missing then insert".
- Non-thread-safe types held in static or singleton fields: `SimpleDateFormat`, `HashMap`,
  `ArrayList`, `StringBuilder`.
- Spring singletons with instance fields that hold per-request data.
- JavaScript: promises not awaited, `async` callbacks inside `forEach` (the loop does not wait),
  missing `await` before a call whose errors should be caught.
- Double-checked locking without `volatile`.

## Security basics

- SQL, LDAP, shell or template strings built by concatenating input. Use parameters or argument
  lists.
- User input used in a file path without normalising and checking the result stays in the allowed
  directory.
- Output written into HTML without escaping; Angular `bypassSecurityTrust*` or `innerHTML` with
  untrusted data.
- Secrets, tokens or passwords in code, config committed to the repo, or log lines.
- TLS verification turned off, `TrustAllCerts`, `rejectUnauthorized: false`.
- New endpoint or handler missing the authorization check that its neighbours have.
- Deserialising untrusted data into arbitrary types.

## Behaviour changes callers may depend on

- Changed default values, changed sort order, changed return value for empty or missing input.
- A removed null check or validation that a caller relied on.
- A public method signature or JSON field renamed without updating all callers and clients.
- Changed exception type thrown.

## Tests in the diff

- Does a new or changed test actually assert the behaviour it names, or would it pass with the bug
  still in place?
- Was a failing test changed to match new behaviour without a reason in the diff?
