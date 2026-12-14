---
name: dx-code-review-security
description: 'Use when a request about a pull request or merge request asks only about its security: secrets, injection, authorisation, real personal data, and untrusted input that reaches a dangerous sink. Triggers on "security review of PR 12", "check this merge request for vulnerabilities", "is there an SSRF or path traversal here". Runs the Security facet of dx-code-review, which posts once. Not for the issue and tests (dx-code-review-contract), bugs (dx-code-review-correctness), duplication, simplicity, or speed (dx-code-review-quality), or a general or full review (dx-code-review).'
---

# Code review: Security facet

Runs the Security angle on a pull request's diff. Returns candidates to
`dx-code-review`, which posts them.

## 1. Find who asked

Check these in order and take the first that fits:

- The prompt says it is a facet run dispatched by `dx-code-review`, and gives the request and `{head_sha}` → Step 2.
- Anything else, such as a person who asks for this facet ("security review of PR 12") → run [../dx-code-review/SKILL.md](../dx-code-review/SKILL.md) with Security as the only named facet, and stop. That sequence dispatches this skill as a facet run.

## 2. Fetch the evidence

Follow [../../../procedures/review-facet.md](../../../procedures/review-facet.md)
§ What a facet run receives, § Fetching the evidence, and § Applying `REVIEW.md`.
A step there that names the failed result → Step 4.

## 3. Run the angle

Run Security from [references/security-angle.md](references/security-angle.md), per
`review-facet.md` § Running the angles. Give each candidate the severity it has
before verification. `dx-code-review` applies the angle's floor after it verifies.

## 4. Return the result

Return the block in `review-facet.md` § Returning the result.

## Rules

- Never post, resolve a thread, edit a file, or commit.
