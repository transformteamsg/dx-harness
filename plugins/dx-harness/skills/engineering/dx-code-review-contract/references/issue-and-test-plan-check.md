# Issue and test plan check

Run as Step 3 of `dx-code-review-contract`, before its angles. The facet never asks the reviewer: where a step below has a question, put it word for word on the result's `Questions` line, with what each answer does, and continue as the step says. `dx-code-review` asks it after every facet returns.

**"PR" below means the request on either forge.** The commands are GitHub's; the GitLab equivalent for each is in the command map of [../../../../procedures/pr-mechanics.md](../../../../procedures/pr-mechanics.md). Report to the developer in their platform's vocabulary.

**When the request and the issue live on different forges**, `closingIssuesReferences` resolves nothing. Read the request description for a `Closes` reference. If it names an issue on another forge, return the question "Which issue number should I check against?", and treat it as no issue linked until the orchestrator passes one. If neither yields one, treat it as no issue linked and follow the branch below.

1. **Resolve the PR.** Fetch its body, linked issues, and commit bodies:
   ```bash
   gh pr view {number} --repo {owner}/{repo} --json body,closingIssuesReferences,commits
   ```
2. **Resolve the linked issue(s).**
   - Read `closingIssuesReferences` from the PR — the issue(s) it will close via `Closes #NNN` / `Fixes #NNN` / `Resolves #NNN`. If more than one is linked, use all of them.
   - If one or more are linked, fetch each: `gh issue view {number} --json title,body`.
   - The orchestrator passed an issue number → fetch it as above, and ask nothing.
   - None are linked → return this question, then continue with no issue for the rest of this check, and skip step 4 below:
     > "No issue is linked to this PR. Pass an issue number to check against, or reply 'proceed' to continue without an issue check."

     A number in reply makes the orchestrator run this facet again with that number. "Proceed" keeps this result.
3. **Check the PR has a test plan.** Look for a section in the PR body under a heading or a bold line that starts with a name in [../../../../procedures/review-defaults.md](../../../../procedures/review-defaults.md) § Test plan headings, in any case. Where `REVIEW.md` replaces those names per [../../../../procedures/review-facet.md](../../../../procedures/review-facet.md) § Applying `REVIEW.md`, use its names instead. If missing, treat it as an empty test plan and continue.
4. **Check the test plan covers each linked issue's contract** (skip if no issue was resolved in step 2). What the contract is depends on the shape of the issue, so read the shape from its headings, which are authoritative. A shape label (`story`, `task`, `chore`, or `bug`) confirms the reading, and an issue written before the four shapes existed carries neither, so never depend on the label alone:

   | Shape | Heading that identifies it | Its contract |
   | --- | --- | --- |
   | Story | a `User story` heading, emoji optional | Each Given-When-Then scenario under `## Acceptance criteria` |
   | Task | `## Parent` | Each scenario under `## Acceptance criteria`, plus each item in the optional `### Also true when done` checklist |
   | Chore | `## What is changing` | Each item under `## Done when` |
   | Bug | `## Steps to reproduce` | The reproduction path, plus the gap between `## Expected behaviour` and `## Actual behaviour` |

   For each contract item across all linked issues, check whether the test plan describes exercising it (semantic match, not exact wording). Carry the contract items to the Requirement match angle, which checks the diff against them.
   - All covered → continue to step 5.
   - **No contract at all** (the issue matches no shape, or its contract section is empty): record "#NNN carries no checkable contract" for the Skipped line, and continue to step 5.
   - Any uncovered → return this question, then continue to step 5, carrying the uncovered items forward to step 6 alongside the test plan's own scenarios:
     > "The test plan doesn't cover these contract items: <list>. Continue the review anyway?"

     "No" makes the orchestrator stop the review and post nothing, so the reviewer can update the PR's test plan first. "Yes" keeps this result.
5. **Read the coverage declaration.** Read it from the request, because this review checks out no branch. The command, the shape, and the rule for which commit wins are in [../../../../procedures/commit-discipline.md](../../../../procedures/commit-discipline.md) § Reading the declaration back.
   - **No commit carries one** → record that this branch has no declaration and continue to step 6. A branch that no harness skill produced carries none, so the absence is normal and never a finding.
   - **A commit carries one** → record every item it lists as manual, with the reason it gives.
6. **Check automated tests correspond to the test plan.** Look at the diff for test files added or modified. For each scenario from the test plan (plus any uncovered contract items carried from step 4), check whether an automated test exercises it. A test that matches an item in [../../../../procedures/test-standards.md](../../../../procedures/test-standards.md), the standard the Test quality angle in [contract-angles.md](contract-angles.md) checks, does not exercise it.
   - All covered → done, continue to the facet's angles.
   - Any scenario with no automated test: the declaration from step 5 decides what happens next.
     - **Answered**: the declaration records the scenario as manual, and the request body names that scenario where a reviewer reads it, such as its test plan or its Manual verification section. File no finding, add no Reviewer To-Do bullet, and count the scenario on the result's `Declared manual` line.
     - **Anything else**: file the finding below. Where the declaration omits the scenario from both headings, say it is incomplete. Where it records the scenario as manual and the request body names it nowhere, say the case reached no reviewer, because a declaration sits in a commit body.

     The finding has two parts:
     - A 🔴 **Important** candidate, "Missing automated test for: <scenario>", with `angle` set to `Issue and test plan check`. It is a confirmed process gap, not a speculative candidate, so `dx-code-review` skips its within-list deduplication, the cap, and verification. It still deduplicates it against the request's open threads.
     - A bullet on the result's `Reviewer To-Do` line, "Manually test: <scenario>". Nothing else adds a bullet to that list.
