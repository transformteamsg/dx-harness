---
name: dx-code-review-correctness
description: 'Use when a request about a pull request or merge request asks only about its correctness: defects in single statements, behaviour the diff removed, and callers or other files it breaks. Triggers on "find the bugs in PR 12", "check this merge request for regressions", "did this signature change break anything". Runs the Correctness facet of dx-code-review, which posts once. Not for the issue and tests (dx-code-review-contract), security (dx-code-review-security), duplication, simplicity, or speed (dx-code-review-quality), or a general or full review (dx-code-review).'
---

# Code review: Correctness facet

Runs the Line-by-line, Removed behaviour, and Cross-file angles on a pull request's
diff. Returns candidates to `dx-code-review`, which posts them.

## 1. Find who asked

Check these in order and take the first that fits:

- The prompt says it is a facet run dispatched by `dx-code-review`, and gives the request and `{head_sha}` → Step 2.
- Anything else, such as a person who asks for this facet ("bug-hunt PR 12") → run [../dx-code-review/SKILL.md](../dx-code-review/SKILL.md) with Correctness as the only named facet, and stop. That sequence dispatches this skill as a facet run.

## 2. Fetch the evidence

Follow [../../../procedures/review-facet.md](../../../procedures/review-facet.md)
§ What a facet run receives, § Fetching the evidence, and § Applying `REVIEW.md`.
A step there that names the failed result → Step 4.

## 3. Run the angles

Run Line-by-line, Removed behaviour, and Cross-file from
[references/correctness-angles.md](references/correctness-angles.md), per
`review-facet.md` § Running the angles. Read each caller, helper, and sibling file
an angle searches per `review-facet.md` § Reading repository files.

Also check each `REVIEW.md` rule that belongs to no angle of any facet.

## 4. Return the result

Return the block in `review-facet.md` § Returning the result.

## Rules

- Never post, resolve a thread, edit a file, or commit.
