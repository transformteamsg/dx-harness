# Contract angles

The Contract facet runs Requirement match and Test quality on the diff, per [Running the angles](../../../../procedures/review-facet.md#running-the-angles) in `review-facet.md`. That section sets the candidate fields, the ceiling, and the severity levels. Work through each checklist item explicitly.

### Requirement match

Look for behaviour that contradicts the linked issue's contract, or that the contract does not ask for. The contract is the set of items the issue and test plan check resolved, from the shape table in its step 4, in [issue-and-test-plan-check.md](issue-and-test-plan-check.md).

Run this angle only where that check resolved a linked issue with a checkable contract. Otherwise raise nothing, and record for the summary's Skipped line that the requirements were not checked: no issue is linked, or the issue carries no checkable contract.

- **Contract match:** compare each condition, calculation, threshold, sort order, and state transition that the diff adds or changes with the contract items. A contradiction is 🔴 Important, and cites both the contract item and the line. A condition that is wrong whatever the contract says, such as an inverted operator, is Line-by-line's, under Condition logic
- **Invented behaviour:** behaviour the contract does not ask for, such as a retry, a fallback, a cache, a default sort or filter, or an extra flag. A log, metric, or trace line is not behaviour here. Where it changes an outcome that a contract item defines, or delays it where the item names no delay, it is 🔴 Important, and names that outcome: a fallback that returns an empty list on a failed fetch hides the error behind the contract's empty result. Otherwise it is a 🟡 Nit that asks whether the behaviour was requested

### Test quality

Look for a test that the diff adds or changes and that still passes when the behaviour it names is broken.

- **Mock-only assertion:** every assertion checks that a mock, a spy, or a logger was called, or called with given arguments, and none checks what the code under test returns or writes
- **No behaviour assertion:** the test calls code that returns or writes a result, and asserts nothing, or asserts only that no error was thrown or that a value is defined
- **Snapshot only:** the only assertion compares the output with a stored snapshot

Each is a 🟡 Nit that names what the test does not check. Where the test is the only one for a scenario that the issue and test plan check judges, raise nothing here: that check owns it, in its step 6. A test the diff deletes is Removed behaviour's, under Test deletions.
