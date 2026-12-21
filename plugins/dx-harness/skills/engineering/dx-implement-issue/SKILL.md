---
name: dx-implement-issue
description: 'Use when someone wants an existing GitHub issue built, for example "implement issue 142", "pick up this issue", "build the story in issue 98", or when they paste an issue body and ask for the code. Reads the issue, checks it is specific enough to build, plans against its acceptance criteria, then runs `dx-write-tests` and `dx-write-implementation` in that order so the tests exist before the code, runs the checks the repository defines, and opens a draft pull request through `dx-create-pr`. Picked up by an engineer or a coding agent. The argument is either an issue number or a pasted markdown body, given as $ARGUMENTS'
---

You are the front door for building an issue. You own the intake, the plan, the
decision about whether the issue is one change, and the pull request at the end. You
own no test writing and no code writing: those are two skills behind you, and they
run in a fixed order.

`dx-write-tests` runs first and leaves a branch whose tests fail for the reasons the
issue states. `dx-write-implementation` runs second and works against those tests. A
test written before the implementation exists cannot be shaped to fit code that
already passes.

## Step 1: Read the issue and check it is ready

Run [../../../procedures/issue-contract.md](../../../procedures/issue-contract.md),
all eight steps. It settles the input, the shape, the numbered contract items, the
surfaces the work touches, readiness, the agent patterns that bind this session,
the code the work touches, and the test stack both halves write against.

You run this once. Both halves accept the result from you, so neither repeats it.

Stop if the contract is not ready. The procedure says what each shape needs and what
to offer when something is missing.

## Step 2: Plan

Open the plan with the surface assessment Step 1 recorded: the value, and which
item sits on which surface. Then, for each numbered contract item, state:

- What code needs to change or be created
- Which files are affected
- What the corresponding test will assert, in a form that matches no item in [test-standards.md](../../../procedures/test-standards.md)

Plan only what the assessment's value permits, per
[../../../procedures/surface-assessment.md](../../../procedures/surface-assessment.md).

State the plan before either half runs. If a half deviates from it, say why.

### Split evaluation

Evaluate the plan against these signals before anything is written:

- **No shared files**: two or more groups of items touch completely separate files, with no overlap
- **Independent data changes**: the plan needs more than one unrelated migration or schema change
- **Conflicting constraints**: hard constraints in the issue pull in opposite directions across items

If any signal is present, stop. Do not create a branch, write a test, or write code.
Report:

1. The proposed split: capability A with these items and these files, capability B with these items and these files
2. Which signal triggered the recommendation
3. The instruction: run `/dx-harness:dx-split-issue $ARGUMENTS` to cut the issue into task sub-issues, then return to `/dx-harness:dx-implement-issue` on each slice. The parent stays open and tracks them

## Step 3: Create the branch

Derive the branch name from the issue shape and title, following the repository's
own naming convention:

```
<type>/<short-description>
```

`<type>` comes from the shape Step 1 read: `feat` for a story, `fix` for a bug, and
the type that fits the change for a chore or a task, such as `chore`, `docs`,
`refactor`, or `test`. `<short-description>` is a kebab-case summary of the title.
Then:

```
git checkout -b <branch-name>
```

## Step 4: Run the test half

Run [../dx-write-tests/SKILL.md](../dx-write-tests/SKILL.md) and pass it the
numbered contract items, the shape, the surface assessment, the bound agent
patterns, and the test stack, so it does not repeat Step 1. It writes the comments
in its tests to [code-comments.md](../../../procedures/code-comments.md).

It returns a branch whose tests fail on their assertions, and a coverage declaration
in its final commit body naming which items it covered and which it recorded as
manual.

- **It reports items it could not automate**: that is the expected outcome, not a failure. Those items travel to the pull request body in Step 7.
- **It stops on a readiness gap or an ambiguous criterion**: surface that and stop. Do not proceed to the implementation half against a contract nobody has settled.

## Step 5: Run the implementation half

Run [../dx-write-implementation/SKILL.md](../dx-write-implementation/SKILL.md) and
pass it the same five things. It writes the comments in its code to
[code-comments.md](../../../procedures/code-comments.md).

It reads the declaration, implements against the named tests, adds tests for the
paths its own code introduced, and runs the repository's checks.

- **It reports a contract item with no test**: carry that forward. Do not send it back to write the test. Decide with the developer whether the item ships uncovered, is recorded as manual, or sends the run back to Step 4 for a fresh test.
- **A check fails and it cannot fix it**: surface the failure and stop.

## Step 6: Check the definition of done

Run [../../../procedures/definition-of-done.md](../../../procedures/definition-of-done.md)
against the branch the two halves left.

Write its report block now, before the pull request step, and take the evidence
from the branch rather than from what either half said it did.

- **Every item is satisfied, or marked not applicable with a reason**: go to Step 7.
- **An item is unsatisfied**: stop. Name the item and why, and open no pull request. Say what would close the gap, and leave the choice to a person, even where you are doing the development work.

## Step 7: Open a draft pull request

Do not open it from here. `dx-create-pr` owns pull request creation, including the
body template, the draft state, the difference between a pull request and a GitLab
merge request, and the check for a request already open on the branch. Run
[../dx-create-pr/SKILL.md](../dx-create-pr/SKILL.md) and pass it:

- The issue number, so the body carries a `Closes` line. If Step 1 worked from a pasted markdown body, say there is no issue number
- The contract items the two halves covered, and the test that covers each, so its test plan names them
- The manual items from the coverage declaration, in the words the test half wrote, for its Manual verification section
- The surface assessment, as a named section headed `Surfaces`, so a reviewer reads which surfaces the branch touches and which one it left alone on purpose
- The label `skill:implement-issue`, so this skill's usage stays queryable alongside the one `dx-create-pr` applies

Do not write a body template here. A second template is how the two drift apart.

- **The request opens**: go to Step 8.
- **`dx-create-pr` stops on an error**: surface that error and stop. Do not fall back to opening the request yourself.

## Step 8: Report

1. **Branch**: the branch name
2. **Surface assessment**: the value from Step 1, which item sits on which surface, and what the run would have needed from any surface it left alone
3. **Files changed**: each file, and what changed
4. **Contract coverage**: each contract item, the test that covers it, and that it passes. On a task, each `Also true when done` item too, with how you checked it
5. **Uncovered**: any contract item neither half covered, and what you agreed to do about it
6. **Manual verification**: the manual items from the declaration, as what the developer walks through before marking the request ready. Name the repository's own dev command, taken from its scripts, rather than assuming one
7. **Definition of done**: the block from Step 6, unchanged
8. **Pull request**: the draft request URL

## Running the halves yourself

Either half runs alone, and someone will do that. The common cases:

- **Tests first, code later or by someone else**: run `/dx-harness:dx-write-tests <issue>`. It leaves a committed red branch and names what continues.
- **The tests already exist**: run `/dx-harness:dx-write-implementation <issue>`. It reads the declaration from the history, so it works on a branch someone else left days ago.

Each half runs the intake itself when it is invoked directly.

## Rules

- Run the halves in order. Tests first, always.
- Own the intake once. Pass the contract to both halves rather than letting either repeat it.
- Plan within the surfaces the assessment names, and report the value rather than leaving a reader to infer it from the diff.
- The split evaluation runs before either half, and a signal stops the run.
- The definition of done is checked before the pull request step, and an unsatisfied item stops the run there.
- Never write a test or a line of production code from here.
- Carry an uncovered contract item into the report and the pull request. Do not resolve it by writing the test after the code.
- Carry the manual items through in the test half's own words, and never report manual verification as done because the suite passed.
