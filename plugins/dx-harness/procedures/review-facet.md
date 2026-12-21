# Review facet (shared procedure)

`dx-code-review` and its four facet skills read this file: `dx-code-review-contract`,
`dx-code-review-correctness`, `dx-code-review-security`, and
`dx-code-review-quality`. A facet run follows every section in order. The
orchestrator reads Severity levels and Reading repository files for its own steps,
and Applying `REVIEW.md` and Applying the default skips on GitLab, where its prepass
script does not run. Its one pass reads the sections that
`dx-code-review/references/one-pass.md` names.

The commands below are GitHub's. For GitLab, use the equivalents in the command map
and the reviewing section of [pr-mechanics.md](pr-mechanics.md).

## What a facet run receives

`dx-code-review` dispatches a facet with these values and nothing else:

- The forge, `{owner}`, `{repo}`, and `{number}`, already resolved per [pr-mechanics.md](pr-mechanics.md) § Resolving the request and its repository
- `{head_sha}`, the head commit the orchestrator read
- `{bundle}`, the evidence bundle's `index.json`, where the orchestrator wrote one. It holds the diff, and files read at `{head_sha}`. Where its `base_sha` is not null, its `diff` holds only the commits after `base_sha`, plus the files of the open threads from `dx-code-review`, and its `full_diff` holds the whole diff
- Where the orchestrator wrote no bundle, the paths to leave out of the diff, per Applying the default skips
- The checklist items to skip, where a CI check covers them, per Declaring CI coverage
- For the Contract facet only, an issue number the reviewer gave, where an earlier run of that facet returned the no-issue question

Do not resolve the repository again, and pass `--repo {owner}/{repo}` to every call.

## Fetching the evidence

Fetch what the facet's own steps name. Every facet checks the head first, also
when it has a bundle:

```bash
gh pr view {number} --repo {owner}/{repo} --json headRefOid
```

- **`headRefOid` equals `{head_sha}`** → continue.
- **It differs** → return the failed result in Returning the result, with the error `the head moved from {head_sha} to <headRefOid>`. A diff of a newer commit does not match what the other facets review.
- **The command fails** → return the failed result, with the command and its error.

Then get the diff. Check these in order and take the first that fits:

- **The prompt gives `{bundle}`, that index file reads, its `error` is null, and its `head_sha` equals `{head_sha}`** → read the file that its `diff` field names. That is the diff. The Contract facet reads the file that its `full_diff` field names instead. The Security facet also reads the file that its `lockfile_diff` field names, where that field is not null. Read the files per Reading repository files, which takes each file the bundle holds from the bundle.
- **Otherwise** → the facet has no bundle. A bundle that does not read, or that has an error, is not a failure. Fetch the diff with `gh pr diff {number} --repo {owner}/{repo}`, remove each path that the prompt says to leave out, and read each file that the run needs at `{head_sha}` per Reading repository files. `gh pr diff` fails → return the failed result, with the command and its error.

## Severity levels

| Level | Blocking | What it means |
|-------|----------|--------------|
| 🔴 **Important** | Yes | A bug that should be fixed before merging. |
| 🟡 **Nit** | No | A minor issue, worth fixing but not blocking. |
| 🟣 **Pre-existing** | No | A bug that exists in the codebase but was not introduced by this PR. |

## Reading repository files

Read every file of the reviewed repository at `{head_sha}`: `REVIEW.md`, the
manifest, each file a finding cites, and the callers, helpers, and sibling files an
angle searches. Never read them from the working directory.

Read the bundle first, where the run has one: in a facet run, a bundle that Fetching
the evidence accepted, and in the orchestrator, the prepass `bundle` where its `error`
is null.

- **A path is a key in its `files`** → read the local file that the key names. It holds the file at `{head_sha}`, with the same line numbers, so cite the repository path and its line.
- **A path is in its `absent` list** → the path does not exist at `{head_sha}`. Take that result with no read.
- **Any other path, or a search** → use the rules below.

Check these in order for a path or a search that the bundle does not settle, and take the first that fits:

- **`git remote get-url origin` names the reviewed repository** → run `git fetch origin {head_sha}` once. Read a file with `git show {head_sha}:<path>`, and search with `git grep <pattern> {head_sha}`.
- **Otherwise** → before the first read, run `git clone --no-checkout <repository URL> <new temporary directory>` outside the working directory, then `git -C <that directory> fetch origin {head_sha}`. Read and search in that clone with the `git` commands above, each run as `git -C <that directory> ...`.
- **The clone or the fetch fails** → read each file with the "Read a file at a commit" command in `pr-mechanics.md` § Reviewing a request. Run no search, but keep reading files at known paths. Record for the summary's Skipped line that the searches did not run.

In a facet run, batch the file reads and searches. Read `REVIEW.md` before the other
files. After its skip rules apply, list every file and search that the angles need at
`{head_sha}`, and run them all in one call: one command that reads the bundle's
local file for each path that the bundle holds, runs `git show {head_sha}:<path>` for
each other file and `git grep <pattern> {head_sha}` for each
search, or several reads and searches in one message. Read or search in a later call
only what an earlier read or search showed you need, and batch each later call the
same way.

Each read has one of three results:

- **Returns the file.**
- **The path does not exist at `{head_sha}`**: `git show` says the path does not exist in the commit, or `gh api` fails with `(HTTP 404)`.
- **Fails**: any other error. A path that is a directory at `{head_sha}` returns no file, so it counts as a failed read.

## Applying `REVIEW.md`

Read `REVIEW.md` at the repository root, per Reading repository files. Only the root
file; ignore any nested one.

- **The read returns the file** → apply it for the rest of the run. It can add rules to check and paths to skip, and replace review defaults.
- **The read fails** → stop, and name the file and the error. A facet run returns the failed result in Returning the result.
- **The path does not exist at `{head_sha}`** → run without it, and say nothing about it. A `REVIEW.md` in the working directory does not change this.

A skip rule is a glob in backticks on a list item under a heading whose text contains
"skip" in any case, at any level, such as `### Skipped paths` under `## Review`. Each
glob in backticks on such a list item is a skip rule, also inside a sentence. A
heading without "skip", such as `## Ignore`, holds no skip rule. The section ends at
the next heading of the same or a higher level. In a glob, `**` matches across
directories, and `*` and `?` match within one name. A glob with no `/`, or with only a
trailing `/`, matches in any directory. A glob that ends in `/` matches every path
under that directory. `scripts/review-prepass.py` applies the same rules for the orchestrator.

Skip rules act on the diff: remove every matching path before any angle runs, so no
angle sees it and it consumes no candidate ceiling or nit budget. Record the skipped
paths for the summary.

A facet checks each added rule that belongs to one of its angles. The Correctness
facet also checks each added rule that belongs to no angle. A finding produced by a
rule from `REVIEW.md` names that rule.

### Overriding a review default

An override is a heading under a heading whose text is `Review defaults`, in any case,
at any level. The overrides end at the next heading of the same or a higher level than
`Review defaults`. An override takes the name of a section in
[review-defaults.md](review-defaults.md), in any case, and holds values in backticks on
list items, as that section does:

```markdown
## Review defaults

### Test files

- Directories: `e2e`, `test`

### Nit cap

- `10`
```

The values replace the default list for that section, so restate each default to keep.
A list item that reads `None`, with no backticks, sets an empty list, as in
`- None` or `- Directories: None`. Under `Test files` and `Snapshot files`, a line that
names directories replaces the directories, and any other line replaces the file name
globs. Under `High-risk paths`, a line that names words replaces the words, and any
other line replaces the globs. A list that `REVIEW.md` does not set keeps its default.
`scripts/review-prepass.py` applies the same rules for the orchestrator.

- **An override has a name that `review-defaults.md` does not have** → keep the defaults, and name the override on the summary's Not applied line.
- **An override has no value in backticks and no `None` item, the nit cap or the line limit is `None` or is not one whole number from 0 up, or a directory, a file name glob, or a high-risk word holds a `/` other than one trailing `/` on a directory** → stop the review, and name the section and the value. Post nothing, and resolve no thread.

The orchestrator applies every override. A facet applies only `Test plan headings`, in
the Contract facet's test plan check.

### Declaring CI coverage

A CI coverage declaration is a list item under a heading whose text is `CI coverage`,
in any case, at any level. The section ends at the next heading of the same or a
higher level. The first value in backticks on the item names a CI check, as `gh pr
checks` lists it. Each later value in backticks names a checklist item: the bold label
of an item in a facet's angle reference, in any case.

```markdown
## CI coverage

- `typecheck` covers `Unresolved reference` and `Type coercion`
- `lint` covers `Error handling`
```

`scripts/review-prepass.py` applies the declaration on GitHub and records the result
in `ci`. A declared check counts by its state at `{head_sha}`:

- **Passed** → the items it covers do not run.
- **Failed** → the orchestrator asks the reviewer whether to stop or continue. On "continue", the items it covers do not run.
- **Pending, skipped, cancelled, or not listed** → the items it covers run.

An item name that no angle reference contains covers nothing. Where the request has no
checks, or the checks cannot be read, every item runs. On GitLab, no declaration
applies, and every item runs.

A facet does not read the declaration. It skips the items that its prompt names.

## Applying the default skips

The orchestrator leaves out the paths that the `Lockfiles` and `Snapshot files`
sections of [review-defaults.md](review-defaults.md) name, with the
lists that remain after the `REVIEW.md` overrides. `scripts/review-prepass.py` applies
the same rules on GitHub. A facet run gets the result through its diff or its prompt,
per Fetching the evidence.

Check each path that remains after the `REVIEW.md` skip rules in order, and take the
first that fits:

- **Its file name matches a glob under `Lockfiles`** → only the Security facet examines it.
- **A directory in it, or its file name, matches `Snapshot files`** → no facet examines it.
- **Otherwise** → every facet that runs examines it.

Record each path that no facet examines, and each lockfile, for the summary's Skipped
line.

## Running the angles

Run every angle the facet's reference file defines, on the diff that remains after
`REVIEW.md`. Work through each checklist item explicitly, rather than scanning for
anything that stands out. Skip each item that the prompt names as covered by a CI
check, and raise no candidate under it.

**Raise every candidate the angle finds, then trim.** Do not stop looking at a count.
Rank what the angle raised, keep the top 6, and record the angle name and the number
trimmed. The ceiling bounds what is posted, not what is examined: an angle that
stops analysing at its sixth candidate loses the seventh defect outright instead of
deferring it.

Each candidate carries:

- `angle`: the angle that raised it
- `file` and `line`
- `severity`: a level from Severity levels, or the floor the angle sets
- `summary` and `failure_scenario`
- `suggestion`: the corrected code
- `evidence`: the `file:line` read at `{head_sha}` that establishes a behaviour claim, or the removed lines of the diff for a Removed behaviour candidate. Leave it empty where the read failed or the angle needs none

Do not verify, deduplicate, or cap the candidates. `dx-code-review` does that across
every facet at once.

## Returning the result

End the run by returning this block, and nothing after it. Omit a line that has no
content, except `Facet` and `Status`.

```
Facet: <facet name>
Status: complete | failed: <the command or file, and its error>
Head: {head_sha}
Model: <the ID of the model that this run is on>
Candidates:
  - <one entry per candidate, with every field from Running the angles>
Truncated: <angle>: <number trimmed>
Skipped: <each Skipped line sentence that applies, and each path REVIEW.md skipped>
Questions: <each question for the reviewer, word for word, and what each answer does>
Declared manual: <number of scenarios>
Reviewer To-Do: <each "Manually test: <scenario>" bullet>
```

A failed result carries `Facet` and `Status` only. Return it as soon as a step
names it, and run no later step.

Never post a comment or a review, never resolve a thread, and never ask the
reviewer a question. Put the question on the `Questions` line, and the orchestrator
asks it.

## Path resolution

This procedure ships with the harness plugin. From a skill directory,
`skills/engineering/<dir>/SKILL.md`, it sits three levels up at
`../../../procedures/review-facet.md`.
