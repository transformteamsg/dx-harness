# dx-harness plugin

Engineering + design skills for agentic product development. Every skill is named
`dx-<name>` and invoked `/dx-harness:dx-<name>`, so typing `/dx` surfaces the whole set.

## Engineering skills

`dx-implement-issue`, `dx-write-tests`, and `dx-write-implementation` share three
procedures in `procedures/`: `issue-contract.md` reads an issue and turns it into a
numbered contract, `surface-assessment.md` decides whether the work touches the
frontend, the backend, both, or neither, and `commit-discipline.md` holds the commit
rules plus the coverage declaration that passes between the two halves.
`dx-implement-issue` also
applies `definition-of-done.md`, which states what must be true before a piece of
code ships, and `dx-create-pr` answers to it in the sections it writes.

| Skill | What it does |
|---|---|
| `/dx-harness:dx-code-review` | Reviews code changes — inline PR comments or local branch review. |
| `/dx-harness:dx-code-review-contract` | Reviews a pull request against its linked issue and test plan only, and posts through `dx-code-review`. |
| `/dx-harness:dx-code-review-correctness` | Reviews a pull request for bugs, removed behaviour, and broken callers only, and posts through `dx-code-review`. |
| `/dx-harness:dx-code-review-security` | Reviews a pull request for security defects only, and posts through `dx-code-review`. |
| `/dx-harness:dx-code-review-quality` | Reviews a pull request for duplication, complexity, slow paths, and wrong-layer fixes only, and posts through `dx-code-review`. |
| `/dx-harness:dx-create-issue` | Front door for issue creation: works out the shape, then hands off to one of the six below. |
| `/dx-harness:dx-create-story` | Creates a user-facing story issue ("As a [persona], I want..."). |
| `/dx-harness:dx-create-task` | Creates a single-discipline slice of a story or chore, engineering or design, linked as a sub-issue. |
| `/dx-harness:dx-create-chore` | Creates a chore issue: maintenance, config, tooling, infrastructure, no user-observable change. |
| `/dx-harness:dx-create-spike` | Creates a spike issue: a time-boxed investigation that answers one question before the team commits to work. |
| `/dx-harness:dx-create-bug` | Creates a bug report with reproduction steps and an expected-versus-actual delta. |
| `/dx-harness:dx-create-epic` | Creates an epic for one outcome that several stories and chores deliver, and links the named issues as sub-issues. |
| `/dx-harness:dx-create-adr` | Records an architecture decision as a numbered MADR file, seeding the ADR directory on first use. |
| `/dx-harness:dx-split-issue` | Cuts an issue that turned out too big into task sub-issues, leaving the parent open to track them. |
| `/dx-harness:dx-implement-issue` | Front door for building an issue: reads it, plans, then runs the two halves below in order. |
| `/dx-harness:dx-write-tests` | Writes one failing test per contract item before any code exists, and records what automation cannot settle. |
| `/dx-harness:dx-write-implementation` | Writes the code that satisfies those tests, and reports any contract item it found no test for. |
| `/dx-harness:dx-create-pr` | Opens a pull request for the current branch, or updates an open one to match new commits. |
| `/dx-harness:dx-lint-setup` | Sets up linting/formatting after detecting project types. |
| `/dx-harness:dx-git-hooks-setup` | Sets up or audits pre-commit / pre-push hooks (Husky or Lefthook). |
| `/dx-harness:dx-update-npm-dependencies` | Audits and updates vulnerable JS/TS deps with a release cooldown. |
| `/dx-harness:dx-house-style-setup` | Turns on the bundled house-style output style, at the scope you pick. |
| `/dx-harness:dx-create-sprint-logs` | Writes a sprint log per workstream: what closed, what carried over, what transfers. |
| `/dx-harness:dx-trim-doc` | Makes a document shorter without changing what it does, and measures the trim against behaviour fixtures. |
| `/dx-harness:dx-trim-leakage` | Finds and fixes prose that reads like a leaked session transcript instead of a fact stated from the repository's current state. |

### Code review with the Claude Code sandbox

With the Claude Code sandbox on, `gh` and `git fetch` can fail its TLS certificate
check. Each context of a review, the orchestrator and every facet, then loses one
call to the failure before it runs the command outside the sandbox. On a measured
full review of a six-file pull request, those five calls cost about 170,000 of 3.1
million tokens.

To remove the failed calls, add `gh` and `git` to `sandbox.excludedCommands` in your
Claude Code settings:

```json
{
  "sandbox": {
    "excludedCommands": ["gh", "git"]
  }
}
```

An excluded command runs outside the sandbox every time, with your own credentials.
Decide whether that fits your machine before you add it.

## Design skills

The design skills orchestrate the DX design loop against a **70-control** standards
catalog (`standards/`), with deterministic `checks/` and a generator/evaluator split
(`agents/dx-design-review.md`). Start with `/dx-harness:dx-design` for orientation and routing.
The shared run procedures (plan approval, implement, design review, rule proposal,
catalogue mechanics, design tickets) live in `procedures/`; rule and waiver questions go
to `/dx-harness:dx-design`, which reads `standards/README.md` and
`procedures/catalogue-mechanics.md` before answering.

| Skill | What it does |
|---|---|
| `/dx-harness:dx-design` | Front door: orientation, context check, routing to the right design skill. |
| `/dx-harness:dx-design-setup` | Per-user tool setup + product context init. |
| `/dx-harness:dx-design-execute` | The full design loop: intent → diverge → plan (gate) → implement → verify. |
| `/dx-harness:dx-design-critique` | Evaluate an existing page → ranked suggestions → gated fixes. |
| `/dx-harness:dx-design-copy` · `dx-design-polish` · `dx-design-motion` · `dx-design-flow` · `dx-design-pattern` | Focused single-dimension passes. |
| `/dx-harness:dx-design-feedback` | Captures harness feedback mid-turn and files it as an issue. |
| `/dx-harness:dx-design-git` | Gitty (🦔), a friendly git companion for designers who design in code. |
| `/dx-harness:dx-design-research-brief` | Builds a user research plan/brief that aligns a study before recruitment. |
