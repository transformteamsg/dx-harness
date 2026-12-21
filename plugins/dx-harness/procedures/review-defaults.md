# Review defaults

`dx-code-review` applies these rules on every pull request. `scripts/review-prepass.py`
reads them from this file, and on GitLab the orchestrator reads them here. A
repository's `REVIEW.md` can replace a list in one section, and add check rules and
skip rules, per [review-facet.md](review-facet.md) § Applying `REVIEW.md`.

Each section holds its values in backticks on list items. A glob matches a file name,
not a path.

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
