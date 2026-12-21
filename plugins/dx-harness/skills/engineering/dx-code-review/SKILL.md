---
name: dx-code-review
description: 'Use when asked to review a pull request or merge request, posting findings as inline comments on the request itself. Triggers on "review this PR", "review this merge request", "full review of PR 12", "give me feedback on this PR", "post findings to PR", "add review comments to the pull request", or any request to review a pull request. Picks the review facets the diff needs, runs them in parallel, and posts one review. Reviews a pull request only: it does not review an uncommitted local working branch.'
---

# Code review

Reviews a pull request by running the facets it needs in parallel subagents, or in
one pass for a small low-risk request, then posts the findings as one review of
inline comments. Works on GitHub pull requests
and GitLab merge requests.

Reads and reports only. Never edits a file, never commits, never issues a merge verdict.

---

## Getting the pull request

- **Link or number provided** → use it, go to the sequence.
- **Nothing provided** → ask, then wait:

  > "Which pull request should I review? Paste the link, or give me the number if it is in this repository."

Never fall back to reviewing the working branch. There is no local-branch mode.

Run the sequence in the session that received the request, not in a subagent: the
sequence starts the facet subagents and asks the reviewer questions.

---

## The standard

Approve better, not perfect. The bar is whether the change leaves the system healthier than it found it.

- **Only 🔴 Important blocks.** Everything else is a suggestion the author may decline without reply.
- **Never issue a merge verdict.** Report the findings and stop. "No blocking findings" is allowed; "good to merge" is not.

The severity levels, and how every file of the reviewed repository is read at
`{head_sha}`, are in [../../../procedures/review-facet.md](../../../procedures/review-facet.md)
§ Severity levels and § Reading repository files.

---

## Facets

Each facet is its own skill. It reads the evidence bundle, or fetches its own
evidence where it has none, runs its angles, and returns candidates. It never posts.

| Facet | Skill | Angles | A request names it with |
| --- | --- | --- | --- |
| Contract | `dx-code-review-contract` | The issue and test plan check, Requirement match, Test quality | the issue, ticket, or story it closes; the test plan; whether the tests test anything; mocks |
| Correctness | `dx-code-review-correctness` | Line-by-line, Removed behaviour, Cross-file | correctness; bugs; logic; regressions; deleted guards, checks, or error handling; callers or other files it breaks |
| Security | `dx-code-review-security` | Security | security; vulnerabilities; secrets, keys, or tokens; injection; auth; personal or customer data; path traversal or SSRF |
| Quality | `dx-code-review-quality` | Reuse, Simplification, Efficiency, Altitude, Comments | quality; duplication; helpers or utils; simpler or hard to read; performance, speed, or queries in loops; the wrong layer; code comments |

Each facet has an agent definition of the same name in
[../../../agents/](../../../agents/). Its `model` field is the model that the facet
runs on, and `inherit` is the session model: the model of the session that received
the request.

Design is not among them. Send a design question to the design skills.

### Choosing the facets

Check these in order and take the first that fits:

- The request asks for a full review ("full review", "every facet", "all angles") → every facet, on the full diff.
- The request asks only about named facets ("security review of PR 12", "only check the tests", "just look for bugs", "did this leak a token") → those facets, and no triage.
- The request asks for a review and adds a facet ("review PR 12 with security", "review it, including quality") → triage below, plus each facet it names.
- Anything else, where `one_pass.eligible` is true → the one pass below, with the facets that triage selects.
- Anything else → triage below.

A request names a facet when it uses the facet's name, one of its angles, or any
wording from the facet's row in the last column of the Facets table. A request with no
review verb ("audit", "check", "did someone...") still names a facet this way.

A request asks only about named facets when it asks about nothing else. A request
that calls a facet its main concern ("mainly", "mostly", "especially") also asks for
a general look, so it adds a facet ("review PR 12, mainly for bugs", "review it,
especially security"). A word from a row that the request mentions but
does not ask about (a helper in "did the new helper break its callers") does not name
that facet.

A request that excludes a facet ("skip security", "nothing about bugs") leaves that
facet out, whichever bullet above fired.

Where `paths.remaining` is empty and `paths.security_only` is not, leave out every
facet except Security, whichever bullet above fired.

Triage reads the paths that remain after `REVIEW.md` and the default skips in
`review-facet.md` § Applying the default skips, and picks each facet whose condition
holds. A lockfile in `paths.security_only` counts for Security only. The prepass
applies these conditions and records the result in `triage`. The test-file,
Markdown, test-plan, lockfile, and snapshot patterns are in
[`review-defaults.md`](../../../procedures/review-defaults.md), and `REVIEW.md` can
replace them per `review-facet.md` § Applying `REVIEW.md`. The prepass records the
values it used in `defaults`.

- **Contract** → a path remains, and the pull request's body or closing references link an issue, its body has a test plan section, or a path is a test file.
- **Correctness** → any path remains.
- **Security** → a path is not Markdown, or a path is a lockfile.
- **Quality** → a path is not Markdown.

Where `scope.mode` is `incremental`, triage takes Contract's condition from every path that remains, and each other facet's condition from the paths in `scope.paths` only.

A facet that triage leaves out does not run. The summary does not mention it.

### The one pass

`one_pass.eligible` is true where the request's changed lines after the skips are
under the line limit, and no path matches a high-risk rule. The limit and the rules
are in `review-defaults.md` § Line limit and § High-risk paths, and `REVIEW.md` can
replace them per `review-facet.md` § Applying `REVIEW.md`.

The one pass runs in this session, per
[references/one-pass.md](references/one-pass.md), and starts no facet subagent. Of
each selected facet, it runs only the checklist items that the reference lists.

---

## The review sequence

Source every read from the forge's CLI. The branch is never checked out and no working-tree file is written.

Write every `summary`, `failure_scenario`, and outcome line following [House
style](../../../procedures/house-style.md). The structural format each comment
type takes is fixed by the references below; house style governs the prose
inside it. Run the lint that its Before you post it section names over each
comment body before you post it.

Read House style and `references/inline-comment-format.md` at step 10, and
`references/summary-format.md` at step 11, not at the start of the run. Where every
path is skipped, or nothing changed, read House style and the summary format at step 4 instead.

Every posted comment ends with this footer, `{model}` replaced by the session model ID (for example `claude-sonnet-4-6`):

```
---
*🤖 dx-code-review · {model}*
👍 helpful / 👎 not helpful
```

The marker line identifies the comment as this skill's on a later run, which is how a re-review is detected. The summary comment also carries the head marker in `references/summary-format.md`, which sets the scope of the next review.

The second line goes on an inline finding only, and the summary comment omits it: a summary is not a finding, so there is nothing there to judge. A 👍 or 👎 on the comment is the author's verdict on whether that finding was worth raising, and step 3 of a later run reads it back.

1. Resolve the forge, the repository, and the request number per [../../../procedures/pr-mechanics.md](../../../procedures/pr-mechanics.md) § Resolving the request and its repository. That procedure owns the URL-beats-remote rule, both forge URL shapes, the bare-number case, the `--repo` discipline, and the CLI check. Do not re-derive any of it here.

   The commands below are GitHub's. For GitLab, use the equivalents in that procedure's command map and its reviewing section; everything else in this sequence is identical. Report in the platform's own vocabulary.

2. **Run the prepass.** On GitHub, one call fetches the request metadata and the review threads, applies `REVIEW.md` at the head commit, and runs the path triage:
   ```bash
   python3 <harness>/scripts/review-prepass.py prepare --repo {owner}/{repo} --number {number}
   ```
   `<harness>` is the plugin root, three levels up from this skill's directory. Add `--full` where the request asks for a full review per the first bullet of Choosing the facets, or asks to review the whole request again rather than the new commits ("from scratch", "all of it, not just the new commits"). The script writes one JSON file and prints it, and the `file` field names it. Take `head_sha`, the thread sets, the paths, the scope, and the triage from it, and make no `gh` call of your own for them. `head_sha` is `{head_sha}`, which every facet receives.

   The `scope` field says which diff the facets examine. Where `scope.mode` is `incremental`, the newest summary from this skill recorded `scope.base_sha`, and that commit is in the history of `{head_sha}`. The bundle's `diff` then holds the commits from `scope.base_sha` to `{head_sha}`, plus the files of the open skill threads, and its `full_diff` holds the whole diff. Otherwise `diff` holds the whole diff, and `scope.reason` says why.

   The `ci` field applies the CI coverage declaration per `review-facet.md` § Declaring CI coverage. `ci.covered` holds each item whose check passed, with its facet and the check. `ci.failed` holds each failed check with the items it covers. `ci.pending` and `ci.not_run` name checks whose items run. `ci.unknown_items` holds each declared name that no angle reference contains. `ci.checks` is `none` where the request has no checks, and `unread` where `gh pr checks` failed, with the error in `ci.error`.

   The `one_pass` field says whether the one pass can replace the facets, per Choosing the facets. `one_pass.lines` is the changed line count after the skips, `one_pass.line_limit` is the limit, and `one_pass.high_risk` holds each path that matches a high-risk rule, with the rule.

   The `bundle` field is the evidence bundle: the diff of the remaining paths, the diff of the lockfiles in `lockfile_diff`, and `REVIEW.md`, the root manifests, and each remaining path read at `{head_sha}`. Where its `error` is null, `bundle.index` is `{bundle}`, which every facet receives. Where its `error` is set, the script still exits 0, and the stop rule below does not apply to that failed call. The review continues with no bundle: send no `{bundle}`, and each facet fetches its own evidence.

   **The script exits with an error**, from a failed `gh` call, a `REVIEW.md` that is not a file, or a `REVIEW.md` override with a value that is not valid → stop the review, print the error, post nothing, and resolve no thread. Do not run the script again.

   On GitLab, the script does not run, and there is no bundle. Fetch the same values with the commands in `pr-mechanics.md` § Reviewing a request: `{head_sha}` is the merge request's head commit, and the thread sets come from its discussions and their award emoji. Read `REVIEW.md` per `review-facet.md` § Applying `REVIEW.md`, including its overrides of `review-defaults.md`. Apply the default skips per `review-facet.md` § Applying the default skips. Take `one_pass.eligible` as true where the added and removed lines of the paths that remain are fewer than the line limit in `review-defaults.md` after `REVIEW.md`, and no path that a facet examines matches its high-risk paths. Pick the facets per Choosing the facets with the values that result. Every GitLab review examines the full diff: take `scope.mode` as `full` with no reason. Apply no CI coverage: every checklist item runs, and the summary has no CI line. A failed `glab` call, or an override with a value that is not valid, stops the review the same way.
3. Read the thread sets from `threads`, for deduplication (analysis step 1) and resolution (step 9):
   - **`all_open`**: every thread whose `isResolved` is false. Used for deduplication in analysis step 1.
   - **`open_skill`**: of those, each thread whose first comment contains `code-review`. Used for resolution in step 9.
   - **`re_review`**: true where any thread's first comment contains `code-review`, resolved or not. Resolved threads count. Used for the re-review rule in analysis step 2.
   - **`feedback`**: the `THUMBS_UP` and `THUMBS_DOWN` totals on the first comment of every skill thread. This is the author's verdict on findings this skill posted before. Carry the totals to the summary.

     **Report the verdicts and nothing more.** One 👎 silences no pattern and drops no finding. Suppression is the registry's, and it has a threshold.
4. Check the scope and the paths in order and take the first that fits:
   - **`scope.mode` is `unchanged`** → print the nothing-changed outcome in [references/summary-format.md](references/summary-format.md) and stop. Start no facet, post nothing, and resolve no thread.
   - **`every_path_skipped` is true** → print the every-path-skipped outcome in [references/summary-format.md](references/summary-format.md), name the rules in `review_md.skip_rules` and the `section` of each entry in `paths.default_skipped`, and stop.
   - **`ci.failed` is not empty** → ask, then wait:

     > "The CI check(s) <checks> failed at <head_sha>. Stop the review, or continue without the checklist items they cover?"

     "Stop" → stop the review, post nothing, and resolve no thread. "Continue" → step 5.
   - **Otherwise** → step 5.

   Carry `paths.skipped`, `paths.default_skipped`, `paths.security_only`, and `ci.covered` to the summary's Skipped line, `review_md.unknown_overrides` and `ci.unknown_items` to its Not applied line, and the rest of `ci` to its CI line. Never wait for a pending check, and never ask about one.
5. Choose the facets, and whether the one pass runs, per Choosing the facets. `triage.selected` holds the facets that triage picks. Where no facet is left, print the every-path-skipped outcome and stop.
6. **Dispatch the facets in parallel.** Where step 5 chose the one pass, run [references/one-pass.md](references/one-pass.md) in this session instead, with the values below that a facet would receive, and start no subagent. Otherwise, start one subagent for each chosen facet from the facet's agent definition, all in one message, so that they run at the same time. Set no model on the dispatch, so the definition's `model` field applies. Give each one this prompt and nothing else:

   > "Facet run dispatched by dx-code-review. Run `<path to the facet's SKILL.md>` on {forge} {owner}/{repo} request {number} at head commit {head_sha}, with the evidence bundle at {bundle}."

   Where there is no `{bundle}`, leave out the bundle clause and add "Leave these paths out of the diff: <paths>." With a bundle, add no such sentence. Its paths are the `path` of each entry in `paths.default_skipped`, and for every facet except Security, the `path` of each entry in `paths.security_only`. Leave out that sentence where it names no path. Add "Skip these checklist items, which a CI check covers: <items>." Its items are the facet's entries in `ci.covered`, and after "continue" in step 4, its entries in each `ci.failed` check. Leave out that sentence where it names no item. Add the issue number where the reviewer gave one in step 7. Wait until every subagent has returned, and start no wake-up, monitor, or polling call while they run.
7. **Collect the results.** Check these in order and take the first that fits:
   - **A subagent does not start, and its error names the model that the facet's agent definition sets** ("unknown model: claude-mini-2", "you do not have access to this model") → start that facet again from the same agent definition, with the dispatch's model set to the session model. Where the dispatch takes only a model family alias, give the session model's family (`opus` for `claude-opus-5-5`). Record the facet and the model that the session cannot use for the summary's Models line, and repeat this step. A second failure of that facet takes the next bullet.
   - **A subagent or the one pass fails, returns no result, or returns `Status: failed`** → stop the review. Post nothing and resolve no thread. Name each facet that failed, or the one pass, and its error. Do not start the facets in place of a failed one pass.
   - **The Contract result has the no-issue question** → ask it. A number in reply → dispatch the Contract facet again with that number, and repeat this step. "Proceed" → keep the result.
   - **The Contract result has the uncovered-items question** → ask it. "No" → stop the review, post nothing, and resolve no thread, including where other facets already returned candidates. "Yes" → step 8.
   - **Otherwise** → step 8.
8. Fetch the repository's pattern overlay:
   ```bash
   gh api "repos/{owner}/{repo}/contents/review/agent-patterns.md?ref={head_sha}" -q '.content' | base64 -d
   ```
   Check the result in order and take the first that fits:
   - **Prints the file** → an overlay. Run analysis steps 2 and 3 as written.
   - **Fails with `(HTTP 404)`** → no overlay. Skip the suppression bullet in analysis step 2 and Part 3 of analysis step 3.
   - **Fails with anything else**, such as `(HTTP 401)`, `(HTTP 403)`, or a network error → stop the review, name the file and the error, post nothing. A request to skip the patterns does not turn this into the 404 branch.

   **Never read `review/agent-patterns.md` from disk.**

   Then run the analysis (below) on every candidate the facets returned.
9. Resolve addressed conversations. Where `open_skill` is non-empty, read the diff from the files that `bundle.full_diff` and `bundle.lockfile_diff` name. With no bundle, fetch the diff with `gh pr diff {number} --repo {owner}/{repo}`. For each open skill thread the current diff has addressed:
    ```bash
    gh api graphql -f query='
    mutation($threadId: ID!) {
      resolveReviewThread(input: {threadId: $threadId}) {
        thread { isResolved }
      }
    }' -f threadId="{thread_id}"
    ```
10. **Post once.** Post every finding that no analysis step dropped, including a missing-test candidate from the Contract facet. Post them as a **single review**, not one comment per finding and not one review per facet: [references/inline-comment-format.md](references/inline-comment-format.md) for the `gh api` invocation and its fallback.
11. Print the outcome and summary per [references/summary-format.md](references/summary-format.md), chosen once for the whole review. Merge each facet's `Model`, `Truncated`, `Skipped`, `Declared manual`, and `Reviewer To-Do` lines into the one summary, take its Scope line and its head marker from `scope`, its CI line from `ci`, and, where the one pass ran, its One pass line from `one_pass`.

---

## Analysis

Run on the candidates from step 8, then return to step 9.

A finding produced by a rule from `REVIEW.md` names that rule.

1. Deduplicate:
   - **Within the candidate list** — same defect at the same location, keep one, whichever facet raised it. A missing-test candidate from the Contract facet skips this bullet.
   - **Against the `all_open` set** from sequence step 3 — where a thread already covers the same issue at the same `path` and `originalLine`, or the same concern in substance whoever posted it, drop the candidate.
2. **Decide how many findings can post, before verification.** No candidate reaches step 3 unless it can still post. A missing-test candidate from the Contract facet skips this step and step 3.
   - **Never cap Important or Pre-existing.**
   - **With an overlay, drop every candidate whose pattern it suppresses:** not tagged, not verified, not posted. Count the drops for the summary. Only an overlay row whose `Status` starts with `suppressed` suppresses a pattern. With no overlay, skip this bullet.
   - **On a re-review (`re_review` is true), hold back every nit, unverified.** Run no script. Carry the count to the summary.
   - **Otherwise cap nits at `{nit_cap}`**: `defaults.nit_cap` in the prepass, or on GitLab the nit cap per `review-defaults.md` after `REVIEW.md`. The cap covers the whole review, across every facet and every angle, so one angle may use all of it. With `{nit_cap}` nits or fewer, keep them all: none is held back, and a nit that step 3 drops has no backfill. With more, the script ranks them; do not rank them yourself. Give it every remaining candidate as a JSON array with its `severity`, `file`, `line`, and `evidence`:
     ```bash
     python3 <harness>/scripts/review-prepass.py cap-nits --prepass <file> <<'EOF'
     [<candidates>]
     EOF
     ```
     It ranks a nit whose `evidence` cites a `file:line` above one that does not, then by diff order. It prints `kept`, the first `{nit_cap}`, and `held_back`, the rest, as positions in that array, counted from 0, in rank order.

     **Backfill a kept nit that step 3 drops:** pull in the first nit left in `held_back`, verify it, and repeat until `{nit_cap}` nits stand or `held_back` is empty. Carry the number still in `held_back`, not `held_back_count`, to the summary.
3. **Verify each surviving candidate in one pass.** Verify in this session, on the session model, never in a subagent, also where the facet that raised a candidate ran on another model. Take one candidate, do all three parts below on it, then take the next. Read every file per `review-facet.md` § Reading repository files.

   Before Part 1 of the first candidate, read in one call, one command or several reads in one message, every file that a surviving candidate names in its `file` or `evidence` field. Where `bundle.error` is null, read a path in `bundle.files` from the local file it names. A path in `bundle.absent` does not exist at `{head_sha}`, so it takes no read. Read each other file at `{head_sha}`. Where a suggestion names a library or a shell command, add all four manifests that Part 2 lists. Read in a later call only a file that the first read did not hold: one that a part below shows you need, or one that a backfilled nit names.

   **Part 1. Label it CONFIRMED, PLAUSIBLE, or REFUTED**, and carry the label into the comment.
   - **CONFIRMED** requires evidence, not inference: for a behaviour claim, hold the `file:line` that establishes it, read at `{head_sha}`. A function named `validateInput` is not evidence that it validates. A candidate's `evidence` field names where to look; read it again rather than trusting it.
   - **A read that fails is no citation.** A claim whose evidence is only in that file is uncited.
   - **A behaviour claim with no citation is dropped**, not downgraded. It never posts and never reaches the summary counts.
   - **PLAUSIBLE by default:** races, nil on rare-but-reachable paths, falsy-zero, off-by-one, regex missing anchor. These post, labelled as plausible. The default yields to evidence: a cited line that settles one makes it CONFIRMED. The shape of the defect never decides the label on its own.
   - **A Removed behaviour finding cites the removal in the diff**, not the file.
   - **REFUTED only when provably wrong** — cite the line or invariant that rules it out.
   - **Drop a REFUTED candidate here**, and run neither part below on it.
   - **A CONFIRMED Security candidate is Important**, whatever severity the facet gave it.

   Citations are required for behaviour claims only. For Simplification, Reuse, Test quality, Altitude, and every Comments item except Stale comment, the diff is the evidence. For Requirement match, the contract item and the diff line are the evidence: a Requirement match finding whose diff line contradicts the quoted item, or adds what the item does not ask for, is CONFIRMED.

   **Part 2. Validate the suggestion against the repo's manifest**, only where the suggestion names a library, a library API, or a shell command. Skip it for any other suggestion. Where it applies, read the manifest (`package.json`, `go.mod`, `requirements.txt`, `Gemfile`) at `{head_sha}`:
   - **Found** → check any library named in the suggestion exists at the installed version; revise it, or note the upgrade it needs.
   - **None** → note that no manifest was found.
   - **The read fails** → note that the manifest could not be read, and name no installed version. The review continues.

   **Part 3. Classify the agent pattern, only where sequence step 8 fetched an overlay.** With no overlay, skip this part, and the finding carries no Recurring pattern line. Where it applies, match the finding's `Pattern name` / `Trigger` against two sources read together:
   - the reviewed repository's `review/agent-patterns.md`, fetched in sequence step 8 — **never read from disk**
   - this skill's [references/agent-pattern-standard.md](references/agent-pattern-standard.md)

   Where both carry the same `AP-NNN`, the repository's row wins. Tag matches `[AI-PATTERN]`.

   **This part reads and tags. It writes nothing.**

---

## Rules

**Code excerpts:** 5–10 lines of context · correct language fence identifier · mark the problem line with `// ←`

**Address the code, never the author:** rewrite any candidate phrased at the developer ("why did you", "you forgot to") before posting. Never submit the original phrasing

**Blocking:** only 🔴 Important blocks. Declining a 🟡 or 🟣 needs no reply

**Problem statements:** name the concrete failure, inputs → wrong output, crash, or data loss. Never "this could be a problem"

**Fix suggestions:** always show corrected code. If no single fix is right, show two options with a one-line tradeoff note

**What looks good:** always include. Specifics only, 2–4 bullets

**Scope:** the nit cap and the re-review rule run at analysis step 2, before verification. Every Important and Pre-existing candidate is verified unless the overlay suppresses its pattern, and every one that survives verification posts

**Repository instructions:** only the root `REVIEW.md` at `{head_sha}` is read. A finding from one of its rules names that rule. Skipped paths leave the diff before any angle sees them, and the summary reports them

**Repository identity:** the reviewed repository comes from the pull request, never the working directory (resolution and the `--repo` discipline live in `pr-mechanics.md`). Every file of it is read at `{head_sha}`, and the pattern overlay is fetched from it, never read from disk

**Working tree:** never edit, create, or commit a file, including `review/agent-patterns.md`

**Refuted findings:** drop silently. No strikethrough, no "considered but dismissed", no mention

**Reviewer To-Do:** one bullet per test-plan scenario the Contract facet's issue and test plan check found no automated test for, phrased as an action ("Manually test: ..."). That check is where every bullet comes from, and it adds none for a scenario the branch's coverage declaration records as manual and the request body already names. A manual check a finding wants goes in that finding's suggestion. Include the section whenever it is non-empty; omit the heading entirely when empty
