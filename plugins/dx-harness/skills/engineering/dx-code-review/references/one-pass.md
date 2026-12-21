# One pass

Run by step 6 of `dx-code-review` where step 5 chose the one pass. Run it in the
session that received the request, and start no subagent. It takes the values that
step 6 gives a facet, and returns one result to step 7.

## 1. Fetch the evidence

Follow [../../../../procedures/review-facet.md](../../../../procedures/review-facet.md)
§ Fetching the evidence and § Applying `REVIEW.md`. Read the diff that the
Correctness facet reads, and the lockfile diff that the Security facet reads where
the bundle names one. Requirement match reads the diff that the Contract facet reads.
A step there that names the failed result → Step 4.

## 2. Resolve the contract

Run this step only where Contract is among the facets that triage selects.

Follow steps 1 and 2 of
[../../dx-code-review-contract/references/issue-and-test-plan-check.md](../../dx-code-review-contract/references/issue-and-test-plan-check.md),
then list the contract items of each linked issue from the shape table in its step 4.
Return no question from that file. Where no issue is linked, or no linked issue
carries a checkable contract, run no Requirement match item, and record for the
Skipped line that the requirements were not checked, and why.

## 3. Run the kept items

For each facet that triage selects, run only the checklist items in its row, from
the reference that the row names, per `review-facet.md` § Running the angles. A
facet that the request excludes stays out.

| Facet | Items | Reference |
| --- | --- | --- |
| Correctness | Every item of Line-by-line, Removed behaviour, and Cross-file | [correctness-angles.md](../../dx-code-review-correctness/references/correctness-angles.md) |
| Security | Every item of Security | [security-angle.md](../../dx-code-review-security/references/security-angle.md) |
| Contract | Contract match and Invented behaviour, under Requirement match | [contract-angles.md](../../dx-code-review-contract/references/contract-angles.md) |
| Quality | Stale comment, under Comments | [quality-angles.md](../../dx-code-review-quality/references/quality-angles.md) |

Run no other item. Reuse, Simplification, Efficiency, Altitude, Test quality, every
other Comments item, and steps 3 to 6 of the issue and test plan check raise nothing
in the one pass, also where the diff holds a defect that one of them would name.

Check each `REVIEW.md` rule that belongs to an angle in the table, or to no angle.

## 4. Return the result

Return the block in `review-facet.md` § Returning the result, with `One pass` as the
`Facet` and the session model on the `Model` line. Leave out the `Questions`,
`Declared manual`, and `Reviewer To-Do` lines.

## Rules

- Never post, resolve a thread, edit a file, or commit. Step 10 of `dx-code-review` posts.
