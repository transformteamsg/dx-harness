---
name: dx-code-review-contract
description: 'Use when a request about a pull request or merge request asks only whether it delivers its linked issue: the issue and test plan check, contract match, invented behaviour, and tests that assert nothing real. Triggers on "does PR 12 do what the issue asks", "review the test plan on this merge request", "are these tests hollow". Runs the Contract facet of dx-code-review, which posts once. Not for bugs (dx-code-review-correctness), security (dx-code-review-security), duplication, simplicity, or speed (dx-code-review-quality), or a general or full review (dx-code-review).'
---

# Code review: Contract facet

Checks a pull request against the issue it closes and against its test plan, then
runs the Requirement match and Test quality angles. Returns candidates to
`dx-code-review`, which posts them.

## 1. Find who asked

Check these in order and take the first that fits:

- The prompt says it is a facet run dispatched by `dx-code-review`, and gives the request and `{head_sha}` → Step 2.
- Anything else, such as a person who asks for this facet ("check PR 12 against its issue") → run [../dx-code-review/SKILL.md](../dx-code-review/SKILL.md) with Contract as the only named facet, and stop. That sequence dispatches this skill as a facet run.

## 2. Fetch the evidence

Follow [../../../procedures/review-facet.md](../../../procedures/review-facet.md)
§ What a facet run receives, § Fetching the evidence, and § Applying `REVIEW.md`.
A step there that names the failed result → Step 5.

## 3. Run the issue and test plan check

Follow [references/issue-and-test-plan-check.md](references/issue-and-test-plan-check.md),
all six steps. It returns the contract items, any questions for the reviewer, the
missing-test candidates, the Reviewer To-Do bullets, and the Declared manual count.

## 4. Run the angles

Run Requirement match and Test quality from
[references/contract-angles.md](references/contract-angles.md), per `review-facet.md`
§ Running the angles. Requirement match takes the contract items from Step 3.

## 5. Return the result

Return the block in `review-facet.md` § Returning the result, with every candidate
from Step 3 and Step 4.

## Rules

- Never post, resolve a thread, edit a file, or commit.
