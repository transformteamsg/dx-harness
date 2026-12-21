# Correctness angles

The Correctness facet runs Line-by-line, Removed behaviour, and Cross-file on the diff, per [Running the angles](../../../../procedures/review-facet.md#running-the-angles) in `review-facet.md`. That section sets the candidate fields, the ceiling, and the severity levels. Work through each checklist item explicitly.

### Line-by-line

Look for defects in individual statements or small expressions.

- **Condition logic:** inverted `==`/`!=`, wrong boolean operator (`&&` vs `||`), missing negation, condition that is always-true or always-false. A condition that is valid on its own terms but contradicts the linked issue's contract is Requirement match's, under Contract match
- **Off-by-one:** boundary comparisons (`<` vs `<=`), slice/index ranges, loop start/end values, fence-post in pagination or chunking. A defensive check whose predicate the diff weakens is Removed behaviour's, under Guards. A boundary that is valid on its own terms but contradicts the linked issue's contract is Requirement match's, under Contract match
- **Null/nil safety:** value used before a null check, null returned by a function and immediately dereferenced by its caller, optional field accessed unconditionally
- **Concurrency:** a concurrent call whose result is never waited for on a path that needs it, or a value read before the work producing it finished. In JS or TypeScript that is a missing `await` or a fire-and-forget promise on a critical path; in Go, a goroutine nobody waits on, a `WaitGroup` never awaited, or shared state written from two goroutines without a lock or channel. Correct work that runs in series when it could run concurrently is Efficiency's, under Sequential I/O
- **Error handling:** catch block that swallows the error (no re-throw, no log, no observable side-effect), error return value ignored at the call site, Go `err` assigned and never checked, unhandled promise rejection, `defer`/`recover` that swallows a panic without logging it. This item owns every catch or handler the diff adds, even where it wraps code that used to propagate. Where the diff deletes a re-throw, log, or check, Removed behaviour owns it. A fallback that changes an outcome the linked issue's contract defines is Requirement match's, under Invented behaviour
- **Type coercion:** implicit comparison between incompatible types, string + number concatenation where arithmetic addition was intended
- **Mutation:** function modifying an argument it doesn't own, shared collection mutated during iteration
- **Unresolved reference:** a new import, call, or config key that does not resolve at the head commit: an export the module does not have, a method its type does not define, a key no config reader reads, or a library API the manifest's pinned version does not ship. Read the target at the head commit, per Reading repository files in `review-facet.md`, and cite it as read there. Resolve a module path as the language's resolver does, and read each candidate file, such as `dates.ts`, `dates.js`, and `dates/index.ts`. Where no candidate exists at the head commit, those read results are the citation
- **Hardcoded value:** an inline URL, timeout, retry count, page size, or role or permission string that the diff adds to production code. Always 🟡 Nit. Where the value differs from the same limit in another layer, it is Cross-file's, under Limit drift, and this item raises nothing for it. A named constant whose value has no derivation is Comments', under Missing reason

### Removed behaviour

Look for functionality that was deleted but whose absence creates a gap.

- **Input validation:** was a null, length, type, or range check removed from an entry point or guard clause?
- **Error propagation:** did the diff delete a re-throw, an error log, an `err` check, or a rejection handler? A catch or handler the diff adds is Line-by-line's, under Error handling
- **Test deletions:** were any tests deleted that cover code paths still present in production code? A test the diff keeps but weakens, so that it no longer asserts on behaviour, is Test quality's
- **Guards:** was a defensive condition removed or its predicate weakened (for example, `> 0` changed to `>= 0`)? This item also owns the callers the change exposes. A requirement the callee adds is Cross-file's, under Precondition strengthening
- **Rate limiting / throttling:** was a call-frequency cap, debounce, or retry limit removed?
- **Observability:** was a log, metric, or trace statement removed from an error path or a significant state transition?

### Cross-file

Look for callers or dependents broken by changes in this diff, and for files that disagree about one value.

Search the repository at the head commit for the callers and users of each symbol that the diff changes, per Reading repository files in `review-facet.md`. Where the bundle's `base_sha` is not null, the diff holds only the newer commits, so the search also finds code that the earlier commits of the request added.

- **Signature changes:** function/method signature changed — are all call sites updated to match?
- **Return type changes:** return shape or type changed — do all callers handle the new shape correctly?
- **Precondition strengthening:** function now requires a new invariant (non-null param, specific ordering, pre-initialised state) — do all callers satisfy it? A check the callee removes or weakens is Removed behaviour's, under Guards
- **Interface / type changes:** a shared type, interface, or schema changed — are all implementations and consumers updated?
- **Shared utility changes:** a utility used in more than one place was changed — check every caller, not just the one that motivated the change. A check the utility removes or weakens is Removed behaviour's, under Guards
- **Limit drift:** a limit, constant, or threshold that the diff sets in one layer and that differs from the same limit in another, such as a frontend that accepts 500 characters and a backend that rejects more than 255. Raise one finding that cites both lines
- **Unhandled enum value:** a value the diff adds to an enum, a union, or a status set, which a consumer's switch, map, or lookup does not handle
- **Unpassed field:** a field the diff adds to a request, a parameter object, or a schema, which no caller passes
- **Error code mapped two ways:** one error code that two files map to different statuses or messages
