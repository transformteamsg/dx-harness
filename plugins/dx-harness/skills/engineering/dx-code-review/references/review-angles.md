# Review angles

Run by analysis step 2, on the diff that step was given. Run every angle below. Work through each checklist item explicitly, rather than scanning for anything that stands out: raise every candidate the angle finds, and let step 2 rank and trim to 6. The ceiling bounds what gets posted, never what gets examined.

Each candidate carries `file`, `line`, `summary`, and `failure_scenario`, plus a severity from the Severity levels table in `SKILL.md`. Security sets its own severity floor, and says so below. Return the candidates to analysis step 3; the labelling, dropping, and posting rules all live in `SKILL.md`.

### Line-by-line

Look for defects in individual statements or small expressions.

- **Condition logic:** inverted `==`/`!=`, wrong boolean operator (`&&` vs `||`), missing negation, condition that is always-true or always-false. A condition that is valid on its own terms but contradicts the linked issue's contract is Requirement match's, under Contract match
- **Off-by-one:** boundary comparisons (`<` vs `<=`), slice/index ranges, loop start/end values, fence-post in pagination or chunking. A defensive check whose predicate the diff weakens is Removed behaviour's, under Guards. A boundary that is valid on its own terms but contradicts the linked issue's contract is Requirement match's, under Contract match
- **Null/nil safety:** value used before a null check, null returned by a function and immediately dereferenced by its caller, optional field accessed unconditionally
- **Concurrency:** a concurrent call whose result is never waited for on a path that needs it, or a value read before the work producing it finished. In JS or TypeScript that is a missing `await` or a fire-and-forget promise on a critical path; in Go, a goroutine nobody waits on, a `WaitGroup` never awaited, or shared state written from two goroutines without a lock or channel. Correct work that runs in series when it could run concurrently is Efficiency's, under Sequential I/O
- **Error handling:** catch block that swallows the error (no re-throw, no log, no observable side-effect), error return value ignored at the call site, Go `err` assigned and never checked, unhandled promise rejection, `defer`/`recover` that swallows a panic without logging it. This item owns every catch or handler the diff adds, even where it wraps code that used to propagate. Where the diff deletes a re-throw, log, or check, Removed behaviour owns it. A fallback that changes an outcome the linked issue's contract defines is Requirement match's, under Invented behaviour
- **Type coercion:** implicit comparison between incompatible types, string + number concatenation where arithmetic addition was intended
- **Mutation:** function modifying an argument it doesn't own, shared collection mutated during iteration
- **Unresolved reference:** a new import, call, or config key that does not resolve at the head commit: an export the module does not have, a method its type does not define, a key no config reader reads, or a library API the manifest's pinned version does not ship. Read the target at the head commit, per Reading repository files in `SKILL.md`, and cite it as read there. Resolve a module path as the language's resolver does, and read each candidate file, such as `dates.ts`, `dates.js`, and `dates/index.ts`. Where no candidate exists at the head commit, those read results are the citation
- **Hardcoded value:** an inline URL, timeout, retry count, page size, or role or permission string that the diff adds to production code. Always 🟡 Nit. Where the value differs from the same limit in another layer, it is Cross-file's, under Limit drift, and this item raises nothing for it

### Removed behaviour

Look for functionality that was deleted but whose absence creates a gap.

- **Input validation:** was a null, length, type, or range check removed from an entry point or guard clause?
- **Error propagation:** did the diff delete a re-throw, an error log, an `err` check, or a rejection handler? A catch or handler the diff adds is Line-by-line's, under Error handling
- **Test deletions:** were any tests deleted that cover code paths still present in production code? A test the diff keeps but weakens, so that it no longer asserts on behaviour, is Test quality's
- **Guards:** was a defensive condition removed or its predicate weakened (for example, `> 0` changed to `>= 0`)? This item also owns the callers the change exposes. A requirement the callee adds is Cross-file's, under Precondition strengthening
- **Rate limiting / throttling:** was a call-frequency cap, debounce, or retry limit removed?
- **Observability:** was a log, metric, or trace statement removed from an error path or a significant state transition?

### Requirement match

Look for behaviour that contradicts the linked issue's contract, or that the contract does not ask for. The contract is the set of items the issue and test plan check resolved, from the shape table in its step 4.

Run this angle only where that check resolved a linked issue with a checkable contract. Otherwise raise nothing, and record for the summary's Skipped line that the requirements were not checked: no issue is linked, or the issue carries no checkable contract.

- **Contract match:** compare each condition, calculation, threshold, sort order, and state transition that the diff adds or changes with the contract items. A contradiction is 🔴 Important, and cites both the contract item and the line. A condition that is wrong whatever the contract says, such as an inverted operator, is Line-by-line's, under Condition logic
- **Invented behaviour:** behaviour the contract does not ask for, such as a retry, a fallback, a cache, a default sort or filter, or an extra flag. A log, metric, or trace line is not behaviour here. Where it changes an outcome that a contract item defines, or delays it where the item names no delay, it is 🔴 Important, and names that outcome: a fallback that returns an empty list on a failed fetch hides the error behind the contract's empty result. Otherwise it is a 🟡 Nit that asks whether the behaviour was requested

### Test quality

Look for a test that the diff adds or changes and that still passes when the behaviour it names is broken.

- **Mock-only assertion:** every assertion checks that a mock, a spy, or a logger was called, or called with given arguments, and none checks what the code under test returns or writes
- **No behaviour assertion:** the test calls code that returns or writes a result, and asserts nothing, or asserts only that no error was thrown or that a value is defined
- **Snapshot only:** the only assertion compares the output with a stored snapshot

Each is a 🟡 Nit that names what the test does not check. Where the test is the only one for a scenario that the issue and test plan check judges, raise nothing here: that check owns it, in its step 6. A test the diff deletes is Removed behaviour's, under Test deletions.

### Security

Look for a change that lets untrusted input reach somewhere it should not, or real personal data reach the repository. Five classes, deliberately few.

- **Secrets in the diff:** was a key, token, password, connection string, or private key added to source, a config file, a fixture, or a test? A committed secret is compromised whether or not the file is later changed, so say that rather than suggesting it be edited out.
- **Injection:** does untrusted input reach a SQL query, a shell command, an HTML or template render, or an eval-like call by concatenation or interpolation rather than through a parameterised or escaping API?
- **Authorisation:** does a new or changed entry point read or write something on behalf of a caller without establishing that the caller may? Look for the check the neighbouring handlers make and this one does not.
- **Real personal data in the diff:** was a fixture, seed, test, or mock populated with data that looks real rather than invented? Singapore NRIC and FIN numbers, phone numbers, addresses, full names beside dates of birth, and anything that could belong to an actual person. Generated test data in a real format is fine; data copied from somewhere real is not.
- **Untrusted input into a dangerous sink:** does caller-controlled data reach a filesystem path, an outbound request URL, a deserialiser, or a redirect target without being constrained to something known-safe? This covers path traversal, server-side request forgery, and unsafe deserialisation.

**One floor, otherwise the usual severity rules: a CONFIRMED security finding is always Important.** A finding you cannot verify still posts, labelled PLAUSIBLE, and being about security does not make it Important.

### Cross-file

Look for callers or dependents broken by changes in this diff, and for files that disagree about one value.

- **Signature changes:** function/method signature changed — are all call sites updated to match?
- **Return type changes:** return shape or type changed — do all callers handle the new shape correctly?
- **Precondition strengthening:** function now requires a new invariant (non-null param, specific ordering, pre-initialised state) — do all callers satisfy it? A check the callee removes or weakens is Removed behaviour's, under Guards
- **Interface / type changes:** a shared type, interface, or schema changed — are all implementations and consumers updated?
- **Shared utility changes:** a utility used in more than one place was changed — check every caller, not just the one that motivated the change. A check the utility removes or weakens is Removed behaviour's, under Guards
- **Limit drift:** a limit, constant, or threshold that the diff sets in one layer and that differs from the same limit in another, such as a frontend that accepts 500 characters and a backend that rejects more than 255. Raise one finding that cites both lines
- **Unhandled enum value:** a value the diff adds to an enum, a union, or a status set, which a consumer's switch, map, or lookup does not handle
- **Unpassed field:** a field the diff adds to a request, a parameter object, or a schema, which no caller passes
- **Error code mapped two ways:** one error code that two files map to different statuses or messages

### Reuse

Look for new code that duplicates something that existed before this diff, or that ignores where the codebase puts that kind of code. Where the copies sit at different layers of one call path, Altitude owns it, under Layered duplication.

- **Utility duplication:** does this logic already exist in a shared, utils, or helpers module?
- **Custom error types:** does this code define a new error class or sentinel value that already exists elsewhere in the codebase?
- **Parsing / serialisation:** does this code re-implement data transformation that a shared formatter or library already provides?
- **Validation:** does this code validate inputs in a way an existing validator already handles?
- **File placement and naming:** is a new file outside the folder that the existing files of its kind share, or named against their pattern, such as `userService.ts` beside `order-service.ts`? Raise one finding for each file. For a helpers or utils module, check the name only: Second helpers module owns where it sits. Always 🟡 Nit
- **Second helpers module:** does the diff add a helpers or utils module while one exists anywhere in the repository? Always 🟡 Nit

### Simplification

Look for complexity that doesn't pay for itself.

- **Redundant variable:** variable assigned once and used once — could inline it without losing clarity
- **Dead branch:** a condition provably always true or always false given surrounding invariants
- **Copy-paste variation:** two or more blocks this diff adds, doing nearly the same thing with minor differences — could be parameterised. Where one copy existed before this diff, it is Reuse's; where the copies sit at different layers of one call path, it is Altitude's
- **Deep nesting:** three or more levels of `if`/loop nesting that a guard clause or extracted function would flatten
- **Unnecessary intermediate:** value transformed through multiple named steps that could be composed directly

### Efficiency

Look for performance problems on reachable paths.

- **Loop-internal constant:** value that doesn't change across iterations computed inside the loop body
- **N+1 I/O:** database query, network call, or file read inside a loop over a result set
- **Sequential I/O:** multiple independent I/O operations run in series when they could run concurrently. This item owns a series that waits correctly for each result; a missing wait, or a value read before its work finished, is Line-by-line's, under Concurrency
- **Over-fetching:** loading a full record or collection when only a small subset of fields or items is needed downstream
- **Blocking hot path:** synchronous or CPU-heavy work on a latency-sensitive request path that should be deferred or offloaded

### Altitude

Look for band-aid patches to shared infrastructure instead of fixing the underlying problem.

- **Special-case parameter:** new parameter added to a shared function whose only purpose is to change behaviour for one specific caller
- **Caller-specific branch:** `if (callerContext === 'X')` or equivalent inside shared infrastructure — shared code shouldn't know about its callers
- **Output patching:** post-processing the result of a shared function at the call site to fix a problem that belongs inside the function itself
- **Layered duplication:** the same logic implemented at multiple layers of one call path (for example, controller + service + repo) because no single layer owns it. This item owns it whether the diff adds one copy or all of them
