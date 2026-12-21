# Code review

`dx-code-review` reviews a GitHub pull request or a GitLab merge request. It posts the
findings as one review of inline comments, plus one summary comment. It reads and
reports only: it never edits a file, never commits, and never issues a merge verdict.

## How a run goes

1. **Resolve the request.** Give a link, or a number in the current repository.
2. **Run the prepass.** On GitHub, `scripts/review-prepass.py` fetches the request
   metadata and the review threads, reads `REVIEW.md` at the head commit, applies the
   skips, and chooses the facets. It also writes the evidence bundle: the diff and the
   changed files, read once at the head commit, for every facet to read. On GitLab, the
   review fetches the same values itself, and there is no bundle.
3. **Choose the facets.** Four facets exist, each its own skill:

   | Facet | Skill | Looks at |
   | --- | --- | --- |
   | Contract | `dx-code-review-contract` | The linked issue, the test plan, and whether the tests test anything |
   | Correctness | `dx-code-review-correctness` | Bugs, removed behaviour, and broken callers |
   | Security | `dx-code-review-security` | Secrets, injection, authorisation, and personal data |
   | Quality | `dx-code-review-quality` | Duplication, simpler code, slow paths, the wrong layer, and code comments |

   A plain "review PR 12" triages the paths that remain after the skips:

   - Contract runs when the request links an issue, its body has a test plan, or a
     test file changed.
   - Correctness runs on any change.
   - Security runs when a path is not Markdown, or a path is a lockfile.
   - Quality runs when a path is not Markdown.

   A request that names a facet ("security review of PR 12") runs only that facet. "Full
   review" runs all four on the full diff.
4. **Run the facets, or one pass.** Each facet runs in its own subagent, all at the same
   time, from the agent definition of the same name in `agents/`. The definition's
   `model` field sets the model that the facet runs on. A small low-risk request gets
   one pass in the main session instead. See [One pass](#one-pass). A facet never
   posts. If a facet fails, the review stops and posts nothing.
5. **Verify and cap.** The review drops duplicates across facets and against open
   threads. It labels each remaining finding CONFIRMED or PLAUSIBLE, and drops each one
   that evidence refutes. Verification always runs on the session model. A first review
   posts at most five nits across the whole review. Important findings are never capped.
6. **Post once.** The review posts one review with every inline comment, then one
   summary. The summary records the head commit, which sets the scope of the next
   review.

To run a single facet yourself, call its skill, for example
`/dx-harness:dx-code-review-security 12`.

## What the review leaves out

The summary names everything that the review leaves out, on its Skipped line.

- **Default skips.** Lockfiles and snapshot files leave the diff. The Security facet
  still reads lockfiles, because a lockfile change can add a vulnerable or malicious
  package. A request that changes only lockfiles runs the Security facet alone.
- **`REVIEW.md` skip rules.** A path that a skip rule names leaves the diff.
- **CI coverage.** Where `REVIEW.md` declares that a CI check covers an angle item, and
  that check passed at the head commit, the item does not run. A pending check, or a
  check that did not run, leaves its items in. A failed check makes the review ask
  whether to stop or continue.

## Re-reviews

A run on a request that already has a summary from this skill is a re-review.

- The review examines only the commits since the head commit that the last summary
  recorded, plus the files of its own open threads.
- The Contract facet still reads the full diff, because whether the request meets its
  issue is a property of the whole request.
- The Cross-file angle searches the repository at the head commit, so it finds a new
  commit that breaks code from an earlier one.
- Every nit is held back. Only Important and Pre-existing findings post.
- The review examines the full diff when the recorded commit is not in the history,
  for example after a rebase, or when the last summary records no commit. Ask for a
  review "from scratch" to get the full diff on purpose.
- With no new commits, the review posts nothing.

## One pass

A request gets one pass, not four facet subagents, when both conditions hold:

- Its changed lines, after the skips, are fewer than the line limit.
- No path matches a high-risk path, such as authentication, payment, a migration, a CI
  workflow, or a dependency manifest.

The one pass runs only the checklist items that can give an Important finding, and
drops the items that are always nits. A request that names a facet, or asks for a full
review, does not get the one pass.

## Changing the defaults

`procedures/review-defaults.md` holds the values that the review applies on every
request: the test file, Markdown, and test plan patterns, the nit cap, the lockfile
and snapshot lists, the line limit, and the high-risk paths. A repository's
`REVIEW.md` can replace a list in one section, add check rules and skip rules, and
declare CI coverage. See `procedures/review-facet.md` § Applying `REVIEW.md`.
