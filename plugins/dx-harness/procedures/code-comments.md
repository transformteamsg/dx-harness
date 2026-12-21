# Code comments (shared procedure)

This file sets the default standard for a comment in code, in production code and
in tests alike. A skill that writes code writes its comments to this file. A skill
that reviews code checks the comments in the diff against it.

A repository's own comment rule replaces this default. Look for it in the
repository's agent instructions, such as `CLAUDE.md` or `AGENTS.md`, and in its
linter configuration. Where that rule is silent on a case, this file applies to the
case.

The standard is based on chapter 13 of John Ousterhout, *A Philosophy of Software
Design*, "Comments Should Describe Things that Aren't Obvious from the Code".

## Interface comments

An interface comment sits on a public function, method, class, type, or exported
declaration. Write one when the name and the type do not show the whole contract.
State what a caller needs to know and cannot read from the signature:

- **Units and ranges:** the unit of a value, such as milliseconds or cents, and the range it takes.
- **Boundaries:** what happens at an empty input, at a limit, or at the end of a range.
- **Missing values:** what a null, an empty, or an absent value means, as an argument or as a result.
- **Side effects:** what the call writes, sends, caches, or locks.
- **Failure:** what the call throws or returns when it fails, and under which condition.

Do not repeat the name. A comment that reads "Gets the user" on `getUser()` adds
nothing: state the contract, or omit the comment. Omit it when the name and the type
already show the whole contract.

## Implementation comments

An implementation comment sits inside a body, or beside a private detail. Omit a
comment that restates what the code does. Keep a comment that gives a reason the
code does not show:

- **Workaround:** the bug in a dependency, a platform, or a kernel that the code works around, with a citation of its issue or its bug report.
- **Concurrency invariant:** which lock guards a value, which order two operations must take, or what another thread can see.
- **Derivation of a constant:** where a number comes from, such as a measurement, a limit of an external system, or a calculation.
- **Discarded alternative:** the obvious approach the code does not take, and why that approach fails.

Never write a comment that narrates the change or the session, such as "now uses
the cache", "changed to", or "added for this pull request". That text goes in the
commit message.

## Path resolution

This procedure ships with the harness plugin. From a skill directory,
`skills/engineering/<dir>/SKILL.md`, it sits three levels up at
`../../../procedures/code-comments.md`.
