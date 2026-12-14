# Quality angles

The Quality facet runs Reuse, Simplification, Efficiency, and Altitude on the diff, per [Running the angles](../../../../procedures/review-facet.md#running-the-angles) in `review-facet.md`. That section sets the candidate fields, the ceiling, and the severity levels. Work through each checklist item explicitly.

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
