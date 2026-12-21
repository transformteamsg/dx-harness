import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

/* Structural checks for the design skills reading the in-scope rule list
   instead of all of `standards/catalog.yaml`. A skill run decides what it
   reads, so nothing here can exercise a live run. These guard the prose that
   decides it: that every run gets its list from `scripts/in-scope-rules.py`,
   and takes the rules for reading it from the catalogue mechanics. The
   command itself is covered by `in-scope-rules.test.ts`. See issue #478. */

const HARNESS = "plugins/dx-harness";
const MECHANICS = `${HARNESS}/procedures/catalogue-mechanics.md`;
const COMMAND = "in-scope-rules.py";

function read(file: string) {
  return fs.readFileSync(path.join(process.cwd(), file), "utf8");
}

function flat(file: string) {
  return read(file).replace(/\s+/g, " ");
}

function markdownUnder(dir: string): string[] {
  return fs.readdirSync(path.join(process.cwd(), dir), { recursive: true, encoding: "utf8" })
    .filter((file) => file.endsWith(".md"))
    .map((file) => path.join(dir, file));
}

/* The text of one `## ` section, from its heading to the next. */
function section(file: string, heading: string) {
  const text = read(file);
  const start = text.indexOf(`## ${heading}`);
  expect(start, `${file} has no "## ${heading}" section`).toBeGreaterThanOrEqual(0);
  const end = text.indexOf("\n## ", start + 1);
  return text.slice(start, end === -1 ? undefined : end).replace(/\s+/g, " ");
}

const LIST = "The in-scope list";

/* The files a run starts from, and the flags each one passes. A build and a
   critique narrow by product and audience only. A pass narrows to its
   dimension. */
const STARTERS = [
  { file: `${HARNESS}/skills/design/dx-design-execute/SKILL.md`, flags: ["--product", "--audience"], not: ["--dimension"] },
  { file: `${HARNESS}/skills/design/dx-design-critique/SKILL.md`, flags: ["--product", "--audience"], not: ["--dimension"] },
  { file: `${HARNESS}/skills/design/dx-design-critique/pass.md`, flags: ["--dimension"], not: [] },
  { file: `${HARNESS}/procedures/capture.md`, flags: ["--dimension"], not: [] },
  { file: `${HARNESS}/skills/design/dx-design-language/SKILL.md`, flags: ["--product"], not: ["--dimension"] },
];

/* The flags the list command accepts, read from its own help. */
const HELP = spawnSync("python3", [path.join(process.cwd(), HARNESS, "scripts", COMMAND), "--help"], { encoding: "utf8" });
const ACCEPTED = new Set([...(HELP.stdout ?? "").matchAll(/--[a-z][a-z-]*/g)].map((m) => m[0]));

/* Each run of the list command in a file's flattened text, from the script
   name to the end of its code span. */
function listCommands(text: string) {
  return [...text.matchAll(new RegExp(`${COMMAND.replace(".", "\\.")}[^\`]*\``, "g"))].map((m) => m[0]);
}

describe("a run reads only the rules on its list", () => {
  it("the catalogue mechanics give the list command", () => {
    const list = section(MECHANICS, LIST);
    expect(list).toContain(`scripts/${COMMAND}`);
  });

  it.each(STARTERS)("$file gets the list with its own flags", ({ file, flags, not }) => {
    const text = flat(file);
    for (const flag of flags) expect(text, `${file} does not pass ${flag}`).toContain(flag);
    const commands = listCommands(text);
    expect(commands.length, `${file} does not run the list command in a code span`).toBeGreaterThan(0);
    for (const command of commands) {
      for (const flag of not) expect(command, `${file} narrows its list with ${flag}`).not.toContain(flag);
    }
  });

  it.each(STARTERS)("$file passes only flags the list command accepts", ({ file }) => {
    expect(HELP.status, HELP.stderr).toBe(0);
    expect(ACCEPTED.size, `${COMMAND} --help names no flag`).toBeGreaterThan(0);
    const commands = listCommands(flat(file));
    expect(commands.length, `${file} does not run the list command in a code span`).toBeGreaterThan(0);
    const unknown = commands.flatMap((command) => [...command.matchAll(/--[a-z][a-z-]*/g)].map((m) => m[0])).filter((flag) => !ACCEPTED.has(flag));
    expect(unknown, `${file} passes flags ${COMMAND} does not accept`).toEqual([]);
  });
});

/* How a run reports its selection and stops on a failed command is stated in
   the catalogue mechanics, and each starter links there. */
describe("a starter file takes the list rules from the catalogue mechanics", () => {
  it.each(STARTERS)("$file names catalogue-mechanics.md", ({ file }) => {
    expect(flat(file), `${file} does not name catalogue-mechanics.md`).toContain("catalogue-mechanics.md");
  });
});

describe("no design skill or procedure reads the whole catalogue", () => {
  const files = [
    ...markdownUnder(`${HARNESS}/skills/design`),
    ...markdownUnder(`${HARNESS}/procedures`),
    ...markdownUnder(`${HARNESS}/agents`),
  ];

  it("finds the files it checks", () => {
    expect(files.length).toBeGreaterThan(20);
  });

  it("names catalog.yaml nowhere but the catalogue mechanics", () => {
    const naming = files.filter((file) => file !== MECHANICS && read(file).includes("catalog.yaml"));
    expect(naming).toEqual([]);
  });
});
