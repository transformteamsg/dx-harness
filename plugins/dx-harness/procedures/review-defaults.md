# Review defaults

`dx-code-review` applies these rules on every pull request. `scripts/review-prepass.py`
reads them from this file, and on GitLab the orchestrator reads them here. A
repository's `REVIEW.md` can replace a list in one section, and add check rules and
skip rules, per [review-facet.md](review-facet.md) § Applying `REVIEW.md`.

Each section holds its values in backticks on list items. A glob matches a file name,
not a path. The default skips in the last two sections apply after the `REVIEW.md`
skip rules, per `review-facet.md` § Applying the default skips.

## Test files

A path is a test file when a directory in it has one of these names, or when its file
name matches one of these globs.

- Directories: `test`, `tests`, `__tests__`, `spec`
- File names: `*.test.*`, `*.spec.*`, `*_test.*`, `test_*`

## Markdown files

A path is Markdown when its file name matches one of these globs.

- `*.md`, `*.mdx`

## Test plan headings

A request body has a test plan when a heading or a bold line starts with one of these
names, in any case.

- `Test plan`, `Testing`, `How to test`

## Nit cap

The number of nits a first review keeps, a whole number from 0 up. A re-review keeps
none.

- `5`

## Lockfiles

A path is a lockfile when its file name matches one of these globs. Only the
Security facet examines a lockfile.

- `pnpm-lock.yaml`, `package-lock.json`, `yarn.lock`, `bun.lockb`, `go.sum`, `poetry.lock`, `Gemfile.lock`, `Cargo.lock`

## Snapshot files

A path is a snapshot file when a directory in it has one of these names, or when its
file name matches one of these globs. No facet examines it.

- Directories: `__snapshots__`
- File names: `*.snap`

## Line limit

A pull request is small when its changed lines, added plus removed, are fewer than
this number. The count takes only the paths that remain after the `REVIEW.md` skip
rules and the default skips, so a lockfile adds no line. A whole number from 0 up. A
small pull request that changes no high-risk path gets one pass in place of the
facets.

- `200`

## High-risk paths

A path is high-risk when a word in a directory name or the file name is one of these
words, in any case, or when the path matches one of these globs. A word is a run of
letters or a run of digits, and a capital letter that follows a lower-case letter
starts a new word, so `LoginForm.tsx` holds `login`. A glob follows the rules of a
`REVIEW.md` skip rule, so a glob that holds a `/` matches from the repository root.

- Words: `auth`, `login`, `session`, `permission`, `payment`, `billing`, `crypto`, `secret`, `migration`, `migrations`
- Globs: `.github/workflows/**`, `Dockerfile`, `*.tf`, `package.json`, `go.mod`, `requirements.txt`, `Gemfile`
