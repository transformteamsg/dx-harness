---
name: dx-code-review
description: 'Use when asked to review a pull request or merge request, posting findings as inline comments on the request itself. Triggers on "review this PR", "review this merge request", "full review of PR 12", "give me feedback on this PR", "post findings to PR", "add review comments to the pull request", or any request to review a pull request. Picks the review facets the diff needs, runs them in parallel, and posts one review. Reviews a pull request only: it does not review an uncommitted local working branch.'
---

# Code review

Reviews a pull request by running the facets it needs in parallel subagents, then
posts their findings as one review of inline comments. Works on GitHub pull requests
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

Each facet is its own skill. It fetches its own evidence, runs its angles, and
returns candidates. It never posts.

| Facet | Skill | Angles | A request names it with |
| --- | --- | --- | --- |
| Contract | `dx-code-review-contract` | The issue and test plan check, Requirement match, Test quality | the issue, ticket, or story it closes; the test plan; whether the tests test anything; mocks |
| Correctness | `dx-code-review-correctness` | Line-by-line, Removed behaviour, Cross-file | correctness; bugs; logic; regressions; deleted guards, checks, or error handling; callers or other files it breaks |
| Security | `dx-code-review-security` | Security | security; vulnerabilities; secrets, keys, or tokens; injection; auth; personal or customer data; path traversal or SSRF |
| Quality | `dx-code-review-quality` | Reuse, Simplification, Efficiency, Altitude | quality; duplication; helpers or utils; simpler or hard to read; performance, speed, or queries in loops; the wrong layer |

Design is not among them. Send a design question to the design skills.

### Choosing the facets

Check these in order and take the first that fits:

- The request asks for a full review ("full review", "every facet", "all angles") → every facet.
- The request asks only about named facets ("security review of PR 12", "only check the tests", "just look for bugs", "did this leak a token") → those facets, and no triage.
- The request asks for a review and adds a facet ("review PR 12 with security", "review it, including quality") → triage below, plus each facet it names.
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

Triage reads the paths that remain after `REVIEW.md`, and picks each facet whose
condition holds:

- **Contract** → the request links an issue, its body has a "Test plan", "Testing", or "How to test" section, or a path is a test file. A test file sits under a `test`, `tests`, `__tests__`, or `spec` directory, or is named `*.test.*`, `*.spec.*`, `*_test.*`, or `test_*`.
- **Correctness** → any path remains.
- **Security** → a path is not Markdown (`.md` or `.mdx`).
- **Quality** → a path is not Markdown (`.md` or `.mdx`).

A facet that triage leaves out does not run. The summary does not mention it.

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
path is skipped, read House style and the summary format at step 4 instead.

Every posted comment ends with this footer, `{model}` replaced by the current model ID (for example `claude-sonnet-4-6`):

```
---
*🤖 dx-code-review · {model}*
👍 helpful / 👎 not helpful
```

The marker line identifies the comment as this skill's on a later run, which is how a re-review is detected.

The second line goes on an inline finding only, and the summary comment omits it: a summary is not a finding, so there is nothing there to judge. A 👍 or 👎 on the comment is the author's verdict on whether that finding was worth raising, and step 3 of a later run reads it back.

1. Resolve the forge, the repository, and the request number per [../../../procedures/pr-mechanics.md](../../../procedures/pr-mechanics.md) § Resolving the request and its repository. That procedure owns the URL-beats-remote rule, both forge URL shapes, the bare-number case, the `--repo` discipline, and the CLI check. Do not re-derive any of it here.

   The commands below are GitHub's. For GitLab, use the equivalents in that procedure's command map and its reviewing section; everything else in this sequence is identical. Report in the platform's own vocabulary.

2. Fetch request metadata. `headRefOid` is `{head_sha}`, which every facet receives:
   ```bash
   gh pr view {number} --repo {owner}/{repo} --json number,headRefName,headRefOid,baseRefName,title,body,closingIssuesReferences,files
   ```
3. Fetch every existing review thread, for deduplication (analysis step 1) and resolution (step 9):
   ```bash
   gh api graphql -f query='
   query($owner: String!, $repo: String!, $number: Int!) {
     repository(owner: $owner, name: $repo) {
       pullRequest(number: $number) {
         reviewThreads(first: 100) {
           nodes {
             id
             isResolved
             comments(first: 1) {
               nodes {
                 body path originalLine
                 reactionGroups { content users { totalCount } }
               }
             }
           }
         }
       }
     }
   }' -f owner="{owner}" -f repo="{repo}" -F number={number}
   ```
   Derive these sets:
   - **All open threads** — `isResolved` is false. Used for deduplication in analysis step 1.
   - **Open skill threads** — of those, `comments[0].body` contains `code-review`. Used for resolution in step 9.
   - **Any skill thread** — every thread whose `comments[0].body` contains `code-review`, resolved or not. Non-empty means this is a re-review. Resolved threads count. Used for the re-review rule in analysis step 2.
   - **Helpfulness verdicts** — for each skill thread, the `THUMBS_UP` and `THUMBS_DOWN` counts from its first comment's `reactionGroups`. This is the author's verdict on findings this skill posted before. Carry the totals to the summary.

     **Report the verdicts and nothing more.** One 👎 silences no pattern and drops no finding. Suppression is the registry's, and it has a threshold.
4. Apply `REVIEW.md` to the paths from step 2, per `review-facet.md` § Applying `REVIEW.md`. Check these in order and take the first that fits:
   - **The read fails** → stop the review, name the file and the error, post nothing.
   - **Every path matches a skip rule** → print the every-path-skipped outcome in [references/summary-format.md](references/summary-format.md), and stop.
   - **Otherwise** → step 5.
5. Choose the facets per Choosing the facets.
6. **Dispatch the facets in parallel.** Start one subagent for each chosen facet, all in one message, so that they run at the same time. Give each one this prompt and nothing else:

   > "Facet run dispatched by dx-code-review. Run `<path to the facet's SKILL.md>` on {forge} {owner}/{repo} request {number} at head commit {head_sha}."

   Add the issue number where the reviewer gave one in step 7. Wait until every subagent has returned, and start no wake-up, monitor, or polling call while they run.
7. **Collect the results.** Check these in order and take the first that fits:
   - **A subagent fails, returns no result, or returns `Status: failed`** → stop the review. Post nothing and resolve no thread. Name each facet that failed and its error.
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
9. Resolve addressed conversations. Where Open skill threads is non-empty, fetch the diff with `gh pr diff {number} --repo {owner}/{repo}`. For each open skill thread the current diff has addressed:
    ```bash
    gh api graphql -f query='
    mutation($threadId: ID!) {
      resolveReviewThread(input: {threadId: $threadId}) {
        thread { isResolved }
      }
    }' -f threadId="{thread_id}"
    ```
10. **Post once.** Post every finding that no analysis step dropped, including a missing-test candidate from the Contract facet. Post them as a **single review**, not one comment per finding and not one review per facet: [references/inline-comment-format.md](references/inline-comment-format.md) for the `gh api` invocation and its fallback.
11. Print the outcome and summary per [references/summary-format.md](references/summary-format.md), chosen once for the whole review. Merge each facet's `Truncated`, `Skipped`, `Declared manual`, and `Reviewer To-Do` lines into the one summary.

---

## Analysis

Run on the candidates from step 8, then return to step 9.

A finding produced by a rule from `REVIEW.md` names that rule.

1. Deduplicate:
   - **Within the candidate list** — same defect at the same location, keep one, whichever facet raised it. A missing-test candidate from the Contract facet skips this bullet.
   - **Against the All open threads set** from sequence step 3 — where a thread already covers the same issue at the same `path` and `originalLine`, or the same concern in substance whoever posted it, drop the candidate.
2. **Decide how many findings can post, before verification.** No candidate reaches step 3 unless it can still post. A missing-test candidate from the Contract facet skips this step and step 3.
   - **Never cap Important or Pre-existing.**
   - **With an overlay, drop every candidate whose pattern it suppresses:** not tagged, not verified, not posted. Count the drops for the summary. Only an overlay row whose `Status` starts with `suppressed` suppresses a pattern. With no overlay, skip this bullet.
   - **On a re-review (Any skill thread non-empty), hold back every nit, unverified.** Carry the count to the summary.
   - **Otherwise cap nits at 5.** The cap covers the whole review, across every facet and every angle, so one angle may use all 5. Rank a candidate that already cites a `file:line` above one that does not, then diff order; keep the first 5 and carry the number held back to the summary.

     **Backfill a kept nit that step 3 drops:** pull the next ranked nit in, verify it, and repeat until 5 nits stand or the ranked list is empty.
3. **Verify each surviving candidate in one pass.** Take one candidate, do all three parts below on it, then take the next. Read every file per `review-facet.md` § Reading repository files.

   Before Part 1 of the first candidate, read in one call, one command or several reads in one message, every file that a surviving candidate names in its `file` or `evidence` field. Where a suggestion names a library or a shell command, add all four manifests that Part 2 lists. Read in a later call only a file that the first read did not hold: one that a part below shows you need, or one that a backfilled nit names.

   **Part 1. Label it CONFIRMED, PLAUSIBLE, or REFUTED**, and carry the label into the comment.
   - **CONFIRMED** requires evidence, not inference: for a behaviour claim, hold the `file:line` that establishes it, read at `{head_sha}`. A function named `validateInput` is not evidence that it validates. A candidate's `evidence` field names where to look; read it again rather than trusting it.
   - **A read that fails is no citation.** A claim whose evidence is only in that file is uncited.
   - **A behaviour claim with no citation is dropped**, not downgraded. It never posts and never reaches the summary counts.
   - **PLAUSIBLE by default:** races, nil on rare-but-reachable paths, falsy-zero, off-by-one, regex missing anchor. These post, labelled as plausible. The default yields to evidence: a cited line that settles one makes it CONFIRMED. The shape of the defect never decides the label on its own.
   - **A Removed behaviour finding cites the removal in the diff**, not the file.
   - **REFUTED only when provably wrong** — cite the line or invariant that rules it out.
   - **Drop a REFUTED candidate here**, and run neither part below on it.
   - **A CONFIRMED Security candidate is Important**, whatever severity the facet gave it.

   Citations are required for behaviour claims only. For Simplification, Reuse, Test quality, and Altitude, the diff is the evidence. For Requirement match, the contract item and the diff line are the evidence: a Requirement match finding whose diff line contradicts the quoted item, or adds what the item does not ask for, is CONFIRMED.

   **Part 2. Validate the suggestion against the repo's manifest**, only where the suggestion names a library, a library API, or a shell command. Skip it for any other suggestion. Where it applies, read the manifest (`package.json`, `go.mod`, `requirements.txt`, `Gemfile`) at `{head_sha}`:
   - **Found** → check any library named in the suggestion exists at the installed version; revise it, or note the upgrade it needs.
   - **None** → note that no manifest was found, and trace any shell command in the suggestion against the failure modes described.
   - **The read fails** → note that the manifest could not be read, and name no installed version. The review continues.

   **Part 3. Classify the agent pattern, only where sequence step 8 fetched an overlay.** With no overlay, skip this part, and the finding carries no Recurring pattern line. Where it applies, match the finding's `Pattern name` / `Trigger` against two sources read together:
   - the reviewed repository's `review/agent-patterns.md`, fetched in sequence step 8 — **never read from disk**
   - this skill's [references/agent-pattern-standard.md](references/agent-pattern-standard.md)

   Where both carry the same `AP-NNN`, the repository's row wins. Tag matches `[AI-PATTERN]`.

   **This part reads and tags. It writes nothing.**

---

## Rules

**Code excerpts:** 5–15 lines of context · correct language fence identifier · mark the problem line with `// ←`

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
