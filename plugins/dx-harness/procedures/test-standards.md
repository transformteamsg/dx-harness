# Test standards (shared procedure)

This file defines a test that does not exercise the behaviour it names. A skill
that plans or writes a test writes none that matches an item here. A skill that
reviews a test checks it against every item, and sets the severity itself.

The repository's own conventions still decide naming, structure, and assertion
style.

## Assertions that miss the behaviour

A test matches an item here when it still passes with the behaviour it names
broken.

- **Mock-only assertion:** every assertion checks that a mock, a spy, or a logger was called, or called with given arguments, and none checks what the code under test returns or writes.
- **No behaviour assertion:** the test calls code that returns or writes a result, and asserts nothing, or asserts only that no error was thrown or that a value is defined.
- **Snapshot only:** the only assertion compares the output with a stored snapshot.

## Tests that cannot fail

- **Missing file:** a read of a missing file throws, and does not return an empty value. Every negative assertion passes on an empty value.
- **Empty list:** a loop or a parameterised case over a list has a non-empty guard.
- **Negative assertion:** an assertion that something is absent, such as "no findings", has proof that the run happened, such as its exit status or its output.
- **Missing tool:** a case that needs a tool the environment does not have, such as a browser, skips, and does not pass.

## Path resolution

This procedure ships with the harness plugin. From a skill directory,
`skills/engineering/<dir>/SKILL.md`, it sits three levels up at
`../../../procedures/test-standards.md`. From that skill's `references/`
directory, it sits four levels up.
