---
name: dx-code-review-quality
description: 'Use when a request about a pull request or merge request asks only about its code quality: duplicated code, needless complexity, slow paths, and fixes made at the wrong layer. Triggers on "quality review of PR 12", "could this merge request be simpler", "is anything here already in our helpers". Runs the Quality facet of dx-code-review, which posts once. Not for the issue and tests (dx-code-review-contract), bugs (dx-code-review-correctness), security (dx-code-review-security), or a general or full review (dx-code-review).'
---

# Code review: Quality facet

Runs the Reuse, Simplification, Efficiency, and Altitude angles on a pull request's
diff. Returns candidates to `dx-code-review`, which posts them.

## 1. Find who asked

Check these in order and take the first that fits:

- The prompt says it is a facet run dispatched by `dx-code-review`, and gives the request and `{head_sha}` → Step 2.
- Anything else, such as a person who asks for this facet ("quality review of PR 12") → run [../dx-code-review/SKILL.md](../dx-code-review/SKILL.md) with Quality as the only named facet, and stop. That sequence dispatches this skill as a facet run.

## 2. Fetch the evidence

Follow [../../../procedures/review-facet.md](../../../procedures/review-facet.md)
§ What a facet run receives, § Fetching the evidence, and § Applying `REVIEW.md`.
A step there that names the failed result → Step 4.

## 3. Run the angles

Run Reuse, Simplification, Efficiency, and Altitude from
[references/quality-angles.md](references/quality-angles.md), per `review-facet.md`
§ Running the angles. Search the repository per `review-facet.md` § Reading
repository files.

Raise only genuine problems, not cosmetic preferences.

## 4. Return the result

Return the block in `review-facet.md` § Returning the result.

## Rules

- Never post, resolve a thread, edit a file, or commit.
