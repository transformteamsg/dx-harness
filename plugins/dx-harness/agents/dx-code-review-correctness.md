---
name: dx-code-review-correctness
description: 'Runs the Correctness facet for a dx-code-review run. Only dx-code-review starts this agent, with a facet run prompt. For a request from a person, use the dx-code-review-correctness skill.'
model: inherit
---

Read the `SKILL.md` that the prompt names, and follow it from its first step with
the values the prompt gives. Return the result block that it ends with, and nothing
after it.
