# Quality angles

The Quality facet runs Reuse, Simplification, Efficiency, Altitude, and Comments on the diff, per [Running the angles](../../../../procedures/review-facet.md#running-the-angles) in `review-facet.md`. That section sets the candidate fields, the ceiling, and the severity levels. Work through each checklist item explicitly.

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

### Comments

Look for code comments that the diff adds, or leaves unchanged above code the diff changes, and that break the comment standard. Read [code-comments.md](../../../../procedures/code-comments.md) before you run this angle, and judge each comment against it.

Where `REVIEW.md` states a comment rule, that rule is the repository's own comment rule that `code-comments.md` names. Apply it as that file says, and name the rule in each finding it produces. A finding from that rule is a 🟡 Nit unless it is a Stale comment. Take no comment rule from another file of the reviewed repository.

Raise a missing comment only under Missing reason, or where a `REVIEW.md` comment rule asks for that comment. A public function, class, or type with no interface comment raises nothing under the default.

Raise one finding for each comment. Where two items fit one comment, raise the first that fits, in this order: Stale comment, Change narration, Commented-out code, Empty interface comment, Restating comment.

- **Restating comment:** an implementation comment that says only what the code beside it does. Suggest deleting the comment. Always 🟡 Nit
- **Empty interface comment:** an interface comment that says no more than the name and the type it sits on. Suggest deleting it, or stating the contract that the signature does not show. An interface comment that states that contract raises nothing. Always 🟡 Nit
- **Change narration:** a comment that narrates the change, its history, or the session, such as "now uses", "changed to", or "this PR". Suggest moving the text to the commit message. Name `/dx-harness:dx-trim-leakage` in every such finding, as the skill that finds this kind of text. Always 🟡 Nit
- **Missing reason:** code the diff adds at one of the four places that § Implementation comments in `code-comments.md` lists, where no comment, name, or type gives the reason that the place needs. Ask for that reason. For a number, a name that says what the number is for, such as `RETRY_LIMIT`, does not give where it comes from. A value that a called API defines, such as the `0` that `getDay()` returns for Sunday, needs no reason. A literal value that the diff writes inline, with no named constant, is Line-by-line's, under Hardcoded value. Always 🟡 Nit
- **Stale comment:** a comment the diff left unchanged, which no longer matches the code the diff changed below or beside it. Cite the comment's line and the changed line in `evidence`, and suggest the corrected comment. 🔴 Important where the comment now states a behaviour the code does not have, such as a limit, a unit, a return value, or a side effect. 🟡 Nit where it is only less accurate, such as the old name of a renamed helper
- **Commented-out code:** code that the diff adds inside a comment. Suggest deleting it. Always 🟡 Nit
