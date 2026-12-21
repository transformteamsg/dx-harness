# Summary and outcome format

Used by the last step of the review sequence in `SKILL.md`, after everything that survives has been posted. Four outcomes, and each prints something different. Pick the one that matches the whole review, never one per facet, and follow it exactly. Never name a facet that did not run, on any line.

Each posted outcome ends with the head marker below its footer, `{head_sha}` written in full. The next review reads it to examine only the commits after it:

```
<!-- dx-code-review head: {head_sha} -->
```

Each posted outcome also carries the **Scope** line. Build it from `scope` in the prepass:

- **`incremental`**: `This review examined the commits from <base_sha> to <head_sha>, and the files of N open thread(s). The Contract facet read the full diff.` Leave out the clause on the open threads where there are none, and the Contract sentence where Contract did not run.
- **`full`**: `This review examined the full diff at <head_sha>.`, then the sentence for `scope.reason`, where it has one:
  - `not_in_history`: `The last reviewed commit, <base_sha>, is not in the history of <head_sha>.`
  - `no_recorded_head`: `The last summary from this review records no head commit.`
  - `requested`: `A full review was requested.`
  - `compare_failed`: `The commits after <base_sha> could not be compared: <scope.error>.`
  - `no_bundle`: `The diff of the commits after <base_sha> could not be written.`

Write each commit as its first seven characters in backticks, except in the head marker.

- **`scope.mode` is `unchanged`**: post nothing and resolve no thread. Print `Nothing changed since <base_sha>: the head commit is the one that the last review examined. Nothing posted.`
- **Every changed path was skipped by `REVIEW.md` or a default skip, or no facet is left to run**: a lockfile is not skipped, because the Security facet examines it. Post no review and no LGTM. Print `Review skipped — every changed path matched a skip rule in REVIEW.md or a default skip in review-defaults.md.` and name the rules and the default sections that matched. A review that looked at nothing is not a review that found nothing, and LGTM would say it was.
- **No new findings and no open skill threads remaining** (all were resolved in step 9): post the following as a PR comment, then print `Review complete — LGTM posted to PR #{number}.` Put the Scope and Models lines below under `LGTM 👍`, the One pass line where the one pass ran, and the Skipped, Not applied, or CI line too where it would be non-empty.
  ```
  LGTM 👍

  **Scope:** This review examined the full diff at `f0e9d8c`.

  **Models:** <facet> ran on <model ID>, and <facet> on <model ID>.

  **One pass:** This review ran one pass in place of the facets, because the pull request changes N line(s) after the skips, under the limit of M, and no path matches a high-risk rule.

  ---
  *🤖 dx-code-review · {model}*
  <!-- dx-code-review head: {head_sha} -->
  ```
- **Otherwise**: post the following as a PR comment, then print `Review complete — posted N comment(s) to PR #{number}.`

  When there is no important finding, open the summary with `No blocking findings.` on its own line above the table. Omit it when an important finding exists.

  The severity table counts what was **posted**, not what was found. Findings held back, truncated, dropped for a missing citation, or suppressed do not appear in it; each has its own line below. A review that found nine nits and posted none shows `🟡 Nit | 0` and reports the nine on the Held back line.

  Always include the **Scope** and **Models** lines. The Models line names each facet that ran and the model ID from that facet's `Model` line. Its second sentence appears only for a facet that step 7 started again on the session model, and names the model that the session cannot use. Where the one pass ran, the Models line reads `The one pass ran on <model ID>.`, and the **One pass** line follows it, with `one_pass.lines` for N and `one_pass.line_limit` for M. Where the facets ran, leave out the One pass line.

  Include the **Held back**, **Truncated**, **Skipped**, **Not applied**, **CI**, **Declared manual**, **Registry**, **Suppressed**, and **Feedback** lines only when they are non-empty. Never print an empty one. The Feedback line is empty on a first review. The Skipped line carries only those of its sentences that apply. Where the Security facet did not run, the lockfile sentence reads `The lockfile(s) <paths> were not reviewed.` The Registry and Suppressed lines are empty when the overlay fetch returned 404. The Registry line counts posted findings only, and a suppressed drop counts on the Suppressed line alone. The CI line carries one sentence for each check in `ci.failed`, `ci.pending`, and `ci.not_run`, or the sentence for `ci.checks` where it is `none` or `unread`. A failed check appears on the CI line only, so the Skipped line does not repeat its items.
  ```
  ## Code Review Summary

  No blocking findings.

  | Severity | Count |
  |----------|-------|
  | 🔴 Important    | N |
  | 🟡 Nit          | N |
  | 🟣 Pre-existing | N |

  **Scope:** This review examined the commits from `a1b2c3d` to `f0e9d8c`, and the files of N open thread(s). The Contract facet read the full diff.

  **Models:** <facet> ran on <model ID>, and <facet> on <model ID>. <facet> ran on the session model, <model ID>, because the session cannot use <model in its agent definition>.

  **One pass:** This review ran one pass in place of the facets, because the pull request changes N line(s) after the skips, under the limit of M, and no path matches a high-risk rule.

  **Held back:** N further nit(s) found and not posted (cap of {nit_cap} per review), and N new nit(s) suppressed because this is a re-review.

  **Truncated:** the <angle> angle reached its 6-candidate ceiling with N more outstanding.

  **Skipped:** N path(s) matched a skip rule in `REVIEW.md` and were not reviewed. <paths> are snapshot files under `review-defaults.md` and were not reviewed. The lockfile(s) <paths> went to the Security facet only. The requirements were not checked, because <no issue is linked | #NNN carries no checkable contract>. The searches did not run, because the repository could not be cloned or fetched. The checklist item(s) <items> did not run, because the `<check>` check passed at `f0e9d8c`.

  **Not applied:** the `REVIEW.md` override section(s) <names> match no section in `review-defaults.md`, so the review used the defaults. The `CI coverage` item name(s) <names> match no checklist item, so those items ran.

  **CI:** The `<check>` check failed at `f0e9d8c`, so the item(s) <items> did not run. The `<check>` check was pending at `f0e9d8c`, so the items it covers ran. The `<check>` check did not run on this pull request, so the items it covers ran. This pull request has no CI checks, so every checklist item ran: run `/dx-harness:dx-lint-setup` and `/dx-harness:dx-git-hooks-setup` to add checks. The CI checks could not be read, so every checklist item ran: <ci.error>.

  **Declared manual:** N scenario(s) had no automated test and were not reported, because the branch's coverage declaration records them as manual and the request body names them.

  **Registry:** N finding(s) matched a known pattern, and N matched none. The registry is read-only to this review, so nothing was recorded.

  **Suppressed:** N finding(s) were dropped because their pattern is suppressed in this repository's registry.

  **Feedback:** N of M findings from earlier reviews were marked helpful, and N not helpful.

  ## Reviewer To-Do
  - Manually test: <scenario> (one per test-plan scenario with no automated test; omit this section if empty)

  ## What Looks Good
  - 2–4 specific strengths — name the design decision, not just "good code"

  ---
  *🤖 dx-code-review · {model}*
  <!-- dx-code-review head: {head_sha} -->
  ```
