# Code review

`dx-code-review` reviews a pull request or merge request and posts the findings as one
review of inline comments, plus one summary comment. It reads and reports only: it never
edits a file, never commits, and never issues a merge verdict.

## How a run goes

1. **Resolve the request.** A link, or a number in the current repository.
2. **Choose the facets.** Four facets exist, each its own skill:

   | Facet | Skill | Looks at |
   | --- | --- | --- |
   | Contract | `dx-code-review-contract` | The linked issue, the test plan, and whether the tests test anything |
   | Correctness | `dx-code-review-correctness` | Bugs, removed behaviour, and broken callers |
   | Security | `dx-code-review-security` | Secrets, injection, auth, and personal data |
   | Quality | `dx-code-review-quality` | Duplication, simpler code, slow paths, and the wrong layer |

   A plain "review PR 12" triages: Contract runs when an issue is linked, the body has a
   test plan, or a test file changed. Correctness runs on any change. Security and
   Quality run when a path is not Markdown. A request that names a facet ("security
   review of PR 12") runs only that facet. "Full review" runs all four.
3. **Run the facets in parallel.** Each facet is a subagent that fetches its own
   evidence at the head commit, runs its angles, and returns candidates. A facet never
   posts. If one fails, the review stops and posts nothing.
4. **Verify and cap.** The orchestrator drops duplicates across facets, labels each
   remaining finding CONFIRMED or PLAUSIBLE, drops any that evidence refutes, and
   posts at most 5 nits across the whole review. Important findings are never capped.
5. **Post once.** One review with every inline comment, then one summary.

To run a single facet yourself, call its skill, for example
`/dx-harness:dx-code-review-security 12`.

## What a review costs

The figures below come from one run on an atomic pull request: one feature, 9 files, 438
lines added and 5 removed, a linked issue, a test plan, and test files. Triage chose all
four facets. The run used `claude-sonnet-5-5`.

| Part | Tokens | Time |
| --- | --: | --: |
| Contract | 48,074 | 49 s |
| Correctness | 69,115 | 77 s |
| Security | 42,251 | 47 s |
| Quality | 44,684 | 43 s |
| **Facets total** | **204,124** | **77 s** (they ran at once) |

- **Wall time:** 153 s from the request to the posted summary. The facets took about
  77 s of it. Fetching metadata, verifying candidates, and posting took the rest.
- **Output:** 1 important finding, 5 nits posted, and 1 nit held back by the cap.
- **Dollar cost:** the harness reports one token total per facet, not input and output
  separately, so the cost is an estimate. At the rates inferred from that session's
  usage (about $1.57 per million input tokens and $7.83 per million output tokens),
  assuming 90% input and 10% output, the four facets cost about $0.45. At the published
  $3 and $15 rates the same split costs about $0.86. Cached reads make the real figure
  lower than either.
- **Orchestrator tokens:** not measured here. Add them to the facet total for the cost
  of a whole review.

### What moves the cost

- **Facets run.** A named facet costs one of the four rows above. A Markdown-only
  change skips Security and Quality, so it runs two facets at most.
- **Diff size.** Every facet reads the diff and each file a finding cites. A larger or
  more spread-out change costs more in every row.
- **Linked issue.** The Contract facet reads the issue and its parent, so it grows with
  them.

One run is one data point. Record more runs here, with the pull request's size and the
facets chosen, before treating any figure as typical.
