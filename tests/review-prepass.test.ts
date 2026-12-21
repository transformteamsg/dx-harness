import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, expect, it } from "vitest";

/* `scripts/review-prepass.py` runs the steps of a `dx-code-review` run that a
   fixed rule decides. These run it against a stub `gh` on PATH that answers
   from fixture files, so no case reaches the network. See issue #628. */

const SCRIPT = path.join(process.cwd(), "plugins/dx-harness/scripts/review-prepass.py");

/* Each call is logged whole, on one line, so two calls with the same first
   arguments, such as two GraphQL queries, stay distinct. */
const STUB = `#!/bin/sh
printf '%s ' "$@" | tr '\\n' ' ' >> "$FAKE_GH/calls.log"
echo >> "$FAKE_GH/calls.log"
case "$1 $2 $*" in
  "pr view"*) key=pr ;;
  "pr diff"*) key=diff ;;
  "pr checks"*) key=checks ;;
  api\\ *compare/*vnd.github.diff*) key=compare_diff ;;
  api\\ *compare/*) key=compare ;;
  "api graphql"*reviewThreads*) key=threads ;;
  "api graphql"*expression*) key=blobs ;;
  api\\ *contents/REVIEW.md*) key=review ;;
  *) echo "unexpected gh call: $*" >&2; exit 9 ;;
esac
if [ -f "$FAKE_GH/$key.fail" ]; then cat "$FAKE_GH/$key.fail" >&2; exit 1; fi
if [ "$key" = blobs ]; then exec python3 "$FAKE_GH/blobs.py" "$@"; fi
cat "$FAKE_GH/$key.json"
if [ -f "$FAKE_GH/$key.exit" ]; then exit "$(cat "$FAKE_GH/$key.exit")"; fi
`;

/* Answers the file query from tree.json: each `-f <alias>=<sha>:<path>`
   variable gets the blob at that path, so the stub does not depend on the
   order or the aliases the script picks. */
const BLOBS = `import json, os, sys
tree = json.load(open(os.path.join(os.environ["FAKE_GH"], "tree.json")))
out = {}
args = sys.argv[1:]
for flag, value in zip(args, args[1:]):
    if flag != "-f" or value.startswith(("query=", "owner=", "repo=")):
        continue
    alias, _, expression = value.partition("=")
    sha, _, path = expression.partition(":")
    entry = tree.get(path) if sha == "abc123" else None
    if entry is None:
        out[alias] = None
    elif entry == "directory":
        out[alias] = {"__typename": "Tree"}
    elif entry == "binary":
        out[alias] = {"__typename": "Blob", "isBinary": True, "isTruncated": False, "text": None}
    else:
        out[alias] = {"__typename": "Blob", "isBinary": False, "isTruncated": False, "text": entry}
print(json.dumps({"data": {"repository": out}}))
`;

type Fixture = {
  files?: string[];
  /* The lines each file adds and removes. A file not listed adds one line. */
  changes?: Record<string, [number, number]>;
  body?: string;
  closing?: number[];
  threads?: { resolved: boolean; body: string; path?: string; up?: number; down?: number }[];
  /* The bodies of the pull request's comments, oldest first. */
  comments?: string[];
  /* What a compare of the recorded commit and the head commit returns. */
  compare?: { status?: string; diff?: string };
  reviewMd?: string | "directory";
  diff?: string;
  /* The files at the head commit. A path not listed does not exist there. */
  tree?: Record<string, string | "binary" | "directory">;
  /* What `gh pr checks` lists. Left out, the request has no checks, and gh
     exits 1 as it does then. */
  checks?: { name: string; bucket: string }[];
  /* The status gh exits with after it prints the checks. */
  checksExit?: number;
  fail?: Partial<
    Record<"pr" | "threads" | "review" | "diff" | "blobs" | "compare" | "compare_diff" | "checks", string>
  >;
};

function fixture(f: Fixture) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "review-prepass-"));
  const bin = path.join(dir, "bin");
  fs.mkdirSync(bin);
  fs.writeFileSync(path.join(bin, "gh"), STUB, { mode: 0o755 });
  fs.writeFileSync(path.join(dir, "blobs.py"), BLOBS);
  const write = (name: string, value: unknown) =>
    fs.writeFileSync(path.join(dir, name), typeof value === "string" ? value : JSON.stringify(value));
  write("pr.json", {
    number: 12,
    headRefName: "feat/x",
    headRefOid: "abc123",
    baseRefName: "main",
    title: "A change",
    body: f.body ?? "",
    closingIssuesReferences: (f.closing ?? []).map((number) => ({ number })),
    files: (f.files ?? ["src/a.ts"]).map((p) => {
      const [additions, deletions] = f.changes?.[p] ?? [1, 0];
      return { path: p, additions, deletions };
    }),
  });
  write("threads.json", {
    data: {
      repository: {
        pullRequest: {
          comments: { nodes: (f.comments ?? []).map((body) => ({ body })) },
          reviewThreads: {
            nodes: (f.threads ?? []).map((t, i) => ({
              id: `T${i}`,
              isResolved: t.resolved,
              comments: {
                nodes: [
                  {
                    body: t.body,
                    path: t.path ?? "src/a.ts",
                    originalLine: 3,
                    reactionGroups: [
                      { content: "THUMBS_UP", users: { totalCount: t.up ?? 0 } },
                      { content: "THUMBS_DOWN", users: { totalCount: t.down ?? 0 } },
                    ],
                  },
                ],
              },
            })),
          },
        },
      },
    },
  });
  if (f.reviewMd === "directory") write("review.json", [{ type: "file", path: "REVIEW.md/notes.md" }]);
  else if (f.reviewMd !== undefined)
    write("review.json", { type: "file", content: Buffer.from(f.reviewMd).toString("base64") });
  else write("review.fail", "gh: Not Found (HTTP 404)");
  const files = f.files ?? ["src/a.ts"];
  write("diff.json", f.diff ?? files.map((p) => `diff --git a/${p} b/${p}\n`).join(""));
  write("compare.json", `${f.compare?.status ?? "ahead"}\n`);
  write("compare_diff.json", f.compare?.diff ?? "");
  write("tree.json", f.tree ?? Object.fromEntries(files.map((p) => [p, `// ${p}\n`])));
  if (f.checks) write("checks.json", f.checks);
  else write("checks.fail", "no checks reported on the 'feat/x' branch");
  if (f.checksExit !== undefined) write("checks.exit", String(f.checksExit));
  for (const [key, message] of Object.entries(f.fail ?? {})) write(`${key}.fail`, message);
  return { dir, bin, out: path.join(dir, "prepass.json") };
}

function prepare(f: Fixture, extra: string[] = []) {
  const fx = fixture(f);
  const run = spawnSync(
    "python3",
    [SCRIPT, "prepare", "--repo", "acme/widgets", "--number", "12", "--out", fx.out, ...extra],
    { encoding: "utf8", env: { ...process.env, PATH: `${fx.bin}:${process.env.PATH}`, FAKE_GH: fx.dir } },
  );
  const calls = fs.existsSync(path.join(fx.dir, "calls.log"))
    ? fs.readFileSync(path.join(fx.dir, "calls.log"), "utf8").trim().split("\n").map((call) => call.trim())
    : [];
  const written = fs.existsSync(fx.out) ? JSON.parse(fs.readFileSync(fx.out, "utf8")) : null;
  return { status: run.status, stdout: run.stdout, stderr: run.stderr, calls, written, out: fx.out };
}

function capNits(
  candidates: unknown[],
  reReview: boolean,
  extra: string[] = [],
  files = ["src/a.ts", "src/b.ts", "src/c.ts"],
) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "review-prepass-"));
  const file = path.join(dir, "prepass.json");
  fs.writeFileSync(file, JSON.stringify({ paths: { all: files }, threads: { re_review: reReview } }));
  const run = spawnSync("python3", [SCRIPT, "cap-nits", "--prepass", file, ...extra], {
    encoding: "utf8",
    input: JSON.stringify(candidates),
  });
  expect(run.status, run.stderr).toBe(0);
  return JSON.parse(run.stdout);
}

describe("prepare writes the mechanics of a review to one file", () => {
  it("holds the metadata, the head commit, the thread sets, the paths, and the triage", () => {
    const run = prepare({
      files: ["src/a.ts", "tests/a.test.ts", "README.md"],
      closing: [9],
      threads: [
        { resolved: false, body: "a human comment" },
        { resolved: true, body: "x\n*🤖 dx-code-review · m*", up: 2, down: 1 },
        { resolved: false, body: "y\n*🤖 dx-code-review · m*", up: 1 },
      ],
    });
    expect(run.status, run.stderr).toBe(0);
    const out = run.written;
    expect(JSON.parse(run.stdout)).toEqual(out);
    expect(out.file).toBe(run.out);
    expect(out.head_sha).toBe("abc123");
    expect(out.closing_issues).toEqual([9]);
    expect(out.threads.all_open.map((t: { id: string }) => t.id)).toEqual(["T0", "T2"]);
    expect(out.threads.open_skill.map((t: { id: string }) => t.id)).toEqual(["T2"]);
    expect(out.threads.re_review).toBe(true);
    expect(out.threads.feedback).toEqual({ skill_threads: 2, thumbs_up: 3, thumbs_down: 1 });
    expect(out.paths.remaining).toEqual(["src/a.ts", "tests/a.test.ts", "README.md"]);
    expect(out.triage.selected).toEqual(["Contract", "Correctness", "Security", "Quality"]);
  });

  it("runs no gh command twice", () => {
    const run = prepare({});
    expect(run.status, run.stderr).toBe(0);
    expect(run.calls.length, "the script made no gh call").toBeGreaterThan(0);
    const repeated = run.calls.filter((call, i) => run.calls.indexOf(call) !== i);
    expect(repeated, `gh ran more than once: ${repeated.map((call) => call.slice(0, 60)).join("; ")}`).toEqual([]);
    expect(run.calls.find((c) => c.includes("REVIEW.md"))).toContain("ref=abc123");
  });

  it("a first review has no skill thread and no re-review", () => {
    const run = prepare({ threads: [{ resolved: false, body: "a human comment" }] });
    expect(run.written.threads.re_review).toBe(false);
    expect(run.written.threads.open_skill).toEqual([]);
  });
});

/* Issue #629: the orchestrator fetches the evidence once, and every facet
   and verification read it from the bundle. */
describe("prepare writes the evidence bundle that the facets read", () => {
  const read = (file: string) => fs.readFileSync(file, "utf8");

  it("holds the diff, REVIEW.md, the manifests, and each remaining file at the head commit", () => {
    const reviewMd = "## Skip\n- `vendor/**`\n";
    const run = prepare({
      files: ["src/a.ts", "vendor/x.js", "src/gone.ts"],
      reviewMd,
      diff: "diff --git a/src/a.ts b/src/a.ts\n+const a = 1;\n",
      tree: { "src/a.ts": "const a = 1;\n", "vendor/x.js": "skipped\n", "package.json": "{}\n" },
    });
    expect(run.status, run.stderr).toBe(0);
    const bundle = run.written.bundle;
    expect(bundle.error).toBeNull();
    expect(bundle.head_sha).toBe("abc123");
    expect(JSON.parse(read(bundle.index))).toEqual({ ...bundle, index: bundle.index });
    expect(read(bundle.diff)).toBe("diff --git a/src/a.ts b/src/a.ts\n+const a = 1;\n");
    expect(read(bundle.files["src/a.ts"])).toBe("const a = 1;\n");
    expect(read(bundle.files["REVIEW.md"])).toBe(reviewMd);
    expect(read(bundle.files["package.json"])).toBe("{}\n");
    expect(bundle.files).not.toHaveProperty("vendor/x.js");
    expect(bundle.absent).toEqual(expect.arrayContaining(["src/gone.ts", "go.mod", "requirements.txt", "Gemfile"]));
    expect(bundle.absent).not.toContain("vendor/x.js");
  });

  it("fetches the diff once and every file in one query", () => {
    const run = prepare({ files: ["src/a.ts", "src/b.ts", "src/c.ts"] });
    expect(run.status, run.stderr).toBe(0);
    expect(run.calls.filter((c) => c.startsWith("pr diff")), "the diff is not fetched once").toHaveLength(1);
    expect(run.calls.filter((c) => c.startsWith("api graphql") && c.includes("expression")), "the file query does not run once").toHaveLength(1);
    expect(Object.keys(run.written.bundle.files)).toEqual(expect.arrayContaining(["src/a.ts", "src/b.ts", "src/c.ts"]));
  });

  it("records a binary file and a directory as not held, so a facet reads them itself", () => {
    const run = prepare({ files: ["img.png", "src/dir"], tree: { "img.png": "binary", "src/dir": "directory" } });
    expect(run.status, run.stderr).toBe(0);
    const bundle = run.written.bundle;
    expect(bundle.files).not.toHaveProperty("img.png");
    expect(bundle.not_held.map((n: { path: string }) => n.path)).toEqual(["img.png", "src/dir"]);
  });

  it.each(["diff", "blobs"] as const)("a failed %s call leaves no bundle, and the prepass still succeeds", (key) => {
    const run = prepare({ fail: { [key]: "gh: Resource not accessible by integration (HTTP 403)" } });
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.head_sha).toBe("abc123");
    expect(run.written.bundle.error).toContain("(HTTP 403)");
    expect(run.written.bundle).not.toHaveProperty("files");
  });
});

describe("the path triage selects facets from the remaining paths", () => {
  it("a Markdown-only diff with no issue or test plan selects Correctness alone", () => {
    const run = prepare({ files: ["docs/a.md", "docs/b.mdx"] });
    expect(run.written.triage.selected).toEqual(["Correctness"]);
  });

  it.each([
    ["an issue reference in the body", { body: "Part of #12" }],
    ["a test plan heading", { body: "## Test plan\n\n- it works" }],
    ["a test file", { files: ["docs/a.md", "src/__tests__/a.ts"] }],
  ])("%s selects Contract", (_name, f) => {
    expect(prepare({ files: ["docs/a.md"], ...f }).written.triage.selected).toContain("Contract");
  });

  it("a path that a skip rule removes does not select a facet", () => {
    const run = prepare({
      files: ["vendor/lib.js", "docs/a.md"],
      reviewMd: "## Review\n\n### Skipped paths\n\n- `vendor/**`\n",
    });
    expect(run.written.triage.selected).toEqual(["Correctness"]);
  });
});

describe("REVIEW.md skip rules", () => {
  it("a repository with no REVIEW.md records no skip rules", () => {
    const run = prepare({ files: ["src/a.ts"] });
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.review_md).toEqual({ present: false, skip_rules: [], unknown_overrides: [] });
    expect(run.written.paths.skipped).toEqual([]);
  });

  it("reads globs under a skip heading at any level, and ends the section at the next heading", () => {
    const run = prepare({
      files: ["vendor/x/lib.js", "pkg/vendor/y.js", "gen/api.ts", "src/a.lock", "src/keep.ts", "notes/b.ts"],
      reviewMd: [
        "# Review",
        "- `notes/**` is not under a skip heading",
        "## Rules",
        "### Skipped paths",
        "- `vendor/`",
        "- `gen/**` and `*.lock`",
        "```",
        "- `src/**`",
        "```",
        "### Checks",
        "- `src/**` must log errors",
      ].join("\n"),
    });
    expect(run.written.review_md.skip_rules).toEqual(["vendor/", "gen/**", "*.lock"]);
    expect(run.written.paths.skipped).toEqual([
      { path: "vendor/x/lib.js", rule: "vendor/" },
      { path: "pkg/vendor/y.js", rule: "vendor/" },
      { path: "gen/api.ts", rule: "gen/**" },
      { path: "src/a.lock", rule: "*.lock" },
    ]);
    expect(run.written.paths.remaining).toEqual(["src/keep.ts", "notes/b.ts"]);
  });

  it("an anchored single star does not cross a directory", () => {
    const run = prepare({ files: ["src/a.ts", "src/deep/b.ts"], reviewMd: "## Skip\n- `src/*.ts`\n" });
    expect(run.written.paths.remaining).toEqual(["src/deep/b.ts"]);
  });

  it("marks every path skipped when every path matches a rule", () => {
    const run = prepare({ files: ["vendor/a.js", "vendor/b.js"], reviewMd: "## Skip\n- `vendor/**`\n" });
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.every_path_skipped).toBe(true);
    expect(run.written.paths.remaining).toEqual([]);
    expect(run.written.paths.skipped).toHaveLength(2);
    expect(run.written.triage.selected).toEqual([]);
  });

  it("stops when REVIEW.md at the head commit is a directory", () => {
    const run = prepare({ reviewMd: "directory" });
    expect(run.status).toBe(2);
    expect(run.stderr).toMatch(/REVIEW\.md at abc123 is not a file/);
    expect(run.written).toBeNull();
  });
});

describe("a failed gh call stops the script", () => {
  it.each(["pr", "threads", "review"] as const)("a failed %s call names the command and its output", (key) => {
    const run = prepare({ fail: { [key]: "gh: Resource not accessible by integration (HTTP 403)" } });
    expect(run.status).toBe(2);
    expect(run.stderr).toMatch(/command failed: gh /);
    expect(run.stderr).toContain("(HTTP 403)");
    expect(run.written).toBeNull();
  });
});

describe("cap-nits keeps five nits, or none on a re-review", () => {
  /* Eight nits: two cite a file:line in their evidence, and the rest rank by
     diff order. An Important and a missing-test candidate are not capped. */
  const candidates = [
    { severity: "🟡 Nit", file: "src/c.ts", line: 1, evidence: "" },
    { severity: "🟡 Nit", file: "src/b.ts", line: 9, evidence: "" },
    { severity: "🔴 Important", file: "src/a.ts", line: 1, evidence: "src/a.ts:1" },
    { severity: "🟡 Nit", file: "src/c.ts", line: 4, evidence: "src/c.ts:4" },
    { severity: "🟡 Nit", file: "src/a.ts", line: 7, evidence: "" },
    { severity: "🟡 Nit", file: "src/b.ts", line: 2, evidence: "" },
    { severity: "🟡 Nit", file: "src/a.ts", line: 3, evidence: "" },
    { severity: "🟡 Nit", file: "src/b.ts", line: 5, evidence: "src/b.ts:5" },
    { severity: "🟡 Nit", file: "elsewhere.ts", line: 1, evidence: "" },
    { severity: "nit", file: "src/a.ts", line: 1, evidence: "", missing_test: true },
  ];

  it("ranks cited nits first, then diff order, and keeps five on a first review", () => {
    const result = capNits(candidates, false);
    expect(result.nits).toBe(8);
    expect(result.kept).toEqual([7, 3, 6, 4, 5]);
    expect(result.held_back).toEqual([1, 0, 8]);
    expect(result.held_back_count).toBe(3);
  });

  it("keeps no nit on a re-review", () => {
    const result = capNits(candidates, true);
    expect(result.kept).toEqual([]);
    expect(result.held_back_count).toBe(8);
  });

  it("rejects input that is not an array", () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "review-prepass-"));
    const file = path.join(dir, "prepass.json");
    fs.writeFileSync(file, JSON.stringify({ paths: { all: [] }, threads: { re_review: false } }));
    const run = spawnSync("python3", [SCRIPT, "cap-nits", "--prepass", file], { encoding: "utf8", input: "{}" });
    expect(run.status).toBe(3);
  });
});

/* A defaults file in the shape of procedures/review-defaults.md, with values
   that differ from the shipped ones. */
function defaultsFile(overrides: { markdown?: string; cap?: string; omit?: string } = {}) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "review-defaults-"));
  const file = path.join(dir, "review-defaults.md");
  const parts = {
    "Test files": "- Directories: `checks`\n- File names: `*.check.*`",
    "Markdown files": `- ${overrides.markdown ?? "`*.txt`"}`,
    "Test plan headings": "- `Verification`",
    "Nit cap": `- \`${overrides.cap ?? "2"}\``,
    Lockfiles: "- `deps.lock`",
    "Snapshot files": "- Directories: `__golden__`\n- File names: `*.golden`",
    "Line limit": "- `200`",
    "High-risk paths": "- Words: `auth`\n- Globs: `Dockerfile`",
  };
  const body = Object.entries(parts)
    .filter(([name]) => name !== overrides.omit)
    .map(([name, items]) => `## ${name}\n\n${items}\n`)
    .join("\n");
  fs.writeFileSync(file, `# Review defaults\n\n${body}`);
  return file;
}

describe("the rules come from the review defaults file", () => {
  it("a defaults file with other values changes the triage", () => {
    const run = prepare({ files: ["notes.txt", "src/checks/a.ts"], body: "## Verification" }, [
      "--defaults",
      defaultsFile(),
    ]);
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.triage.reasons.Contract).toBe("the body has a test plan section; a path is a test file");
    expect(run.written.triage.selected).toEqual(["Contract", "Correctness", "Security", "Quality"]);
    const prose = prepare({ files: ["notes.txt"] }, ["--defaults", defaultsFile()]);
    expect(prose.written.triage.selected).toEqual(["Correctness"]);
  });

  it("a defaults file with another nit cap changes how many nits are kept", () => {
    const nits = [1, 2, 3].map((line) => ({ severity: "🟡 Nit", file: "src/a.ts", line, evidence: "" }));
    const result = capNits(nits, false, ["--defaults", defaultsFile({ cap: "2" })]);
    expect(result.kept).toEqual([0, 1]);
    expect(result.held_back_count).toBe(1);
  });

  it.each(["Nit cap", "Markdown files"])("a defaults file with no %s section stops the script", (omit) => {
    const run = prepare({}, ["--defaults", defaultsFile({ omit })]);
    expect(run.status).toBe(2);
    expect(run.stderr).toContain(omit.toLowerCase());
    expect(run.written).toBeNull();
  });

  it("a missing defaults file stops the script", () => {
    const run = prepare({}, ["--defaults", path.join(os.tmpdir(), "no-such-review-defaults.md")]);
    expect(run.status).toBe(2);
    expect(run.stderr).toMatch(/cannot read the review defaults/);
  });
});

/* Issue #638: a `Review defaults` heading in REVIEW.md replaces a default
   list for that repository. */
describe("REVIEW.md overrides the review defaults", () => {
  const overrides = (sections: Record<string, string>) =>
    [
      "## Review defaults",
      ...Object.entries(sections).map(([name, items]) => `\n### ${name}\n\n${items}`),
    ].join("\n") + "\n";
  const e2eOnly = overrides({ "Test files": "- Directories: `e2e`" });

  it("a test directory from REVIEW.md makes its files test files", () => {
    const run = prepare({ files: ["e2e/login.ts"], reviewMd: e2eOnly });
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.triage.reasons.Contract).toBe("a path is a test file");
    expect(run.written.triage.selected).toContain("Contract");
  });

  it("a replaced list drops the default directories", () => {
    const run = prepare({ files: ["spec/user.rb"], reviewMd: e2eOnly });
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.triage.selected).toContain("Correctness");
    expect(run.written.triage.selected).not.toContain("Contract");
  });

  it("a repository with no override gets the defaults", () => {
    const none = prepare({ files: ["spec/user.rb"] });
    const skipsOnly = prepare({ files: ["spec/user.rb"], reviewMd: "## Skip\n- `vendor/**`\n" });
    expect(none.status, none.stderr).toBe(0);
    expect(none.written.defaults?.nit_cap).toEqual(expect.any(Number));
    expect(skipsOnly.written.defaults).toEqual(none.written.defaults);
    expect(skipsOnly.written.review_md?.unknown_overrides).toEqual([]);
    expect(none.written.triage.selected).toContain("Contract");
    expect(skipsOnly.written.triage.selected).toContain("Contract");
  });

  it("a value that is not valid stops the script and names the section and the value", () => {
    const run = prepare({ reviewMd: overrides({ "Nit cap": "- `five`" }) });
    expect(run.status).toBe(2);
    expect(run.stderr).toContain("Nit cap");
    expect(run.stderr).toContain("five");
    expect(run.written).toBeNull();
  });

  it("an unknown override section leaves the defaults in place and is recorded", () => {
    const run = prepare({ files: ["spec/user.rb"], reviewMd: overrides({ "Test dirs": "- `e2e`" }) });
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.review_md.unknown_overrides).toEqual(["Test dirs"]);
    expect(run.written.triage.selected).toContain("Contract");
  });

  /* cap-nits reads the cap from the file that prepare wrote. */
  function capNitsAfter(reviewMd: string, count: number) {
    const run = prepare({ reviewMd });
    expect(run.status, run.stderr).toBe(0);
    const nits = Array.from({ length: count }, (_, i) => ({ severity: "🟡 Nit", file: "src/a.ts", line: i + 1, evidence: "" }));
    const cap = spawnSync("python3", [SCRIPT, "cap-nits", "--prepass", run.out], {
      encoding: "utf8",
      input: JSON.stringify(nits),
    });
    expect(cap.status, cap.stderr).toBe(0);
    return JSON.parse(cap.stdout);
  }

  it("a nit cap above five keeps more nits", () => {
    const result = capNitsAfter(overrides({ "Nit cap": "- `10`" }), 12);
    expect(result.kept).toHaveLength(10);
    expect(result.held_back_count).toBe(2);
  });

  it("a nit cap of zero keeps no nit on a first review", () => {
    const result = capNitsAfter(overrides({ "Nit cap": "- `0`" }), 3);
    expect(result.re_review).toBe(false);
    expect(result.kept).toEqual([]);
    expect(result.held_back_count).toBe(3);
  });

  it.each([
    ["a nit cap with two values", { "Nit cap": "- `3` or `4`" }, "3, 4"],
    ["a test directory that is a path", { "Test files": "- Directories: `e2e/specs`" }, "e2e/specs"],
    ["a Markdown glob that is a path", { "Markdown files": "- `docs/*.md`" }, "docs/*.md"],
  ])("%s stops the script", (_name, sections, value) => {
    const run = prepare({ reviewMd: overrides(sections) });
    expect(run.status).toBe(2);
    expect(run.stderr).toContain(`\`${value}\``);
    expect(run.written).toBeNull();
  });

  it("a known section with no value in backticks stops the script", () => {
    const run = prepare({ reviewMd: overrides({ "Test plan headings": "We use the QA steps heading." }) });
    expect(run.status).toBe(2);
    expect(run.stderr).toContain("Test plan headings");
  });

  it("a file name override keeps the default directories, and a trailing slash names a directory", () => {
    const names = prepare({ files: ["spec/user.rb"], reviewMd: overrides({ "Test files": "- File names: `*.e2e.*`" }) });
    expect(names.written.triage.selected).toContain("Contract");
    const slash = prepare({ files: ["e2e/login.ts"], reviewMd: overrides({ "Test files": "- Directories: `e2e/`" }) });
    expect(slash.written.triage.selected).toContain("Contract");
  });

  it("a test plan heading from REVIEW.md finds the test plan", () => {
    const run = prepare({
      files: ["docs/a.md"],
      body: "## QA steps\n\n- log in",
      reviewMd: overrides({ "Test plan headings": "- `QA steps`" }),
    });
    expect(run.written.triage.reasons.Contract).toBe("the body has a test plan section");
  });

  it("override sections end at the next heading of the same level as Review defaults", () => {
    const run = prepare({
      files: ["e2e/login.ts"],
      reviewMd: overrides({ "Test files": "- Directories: `e2e`" }) + "\n## Notes\n\n### Nit cap\n\n- `five`\n",
    });
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.review_md.unknown_overrides).toEqual([]);
    expect(run.written.triage.selected).toContain("Contract");
  });
});

/* Issue #632: lockfiles and snapshot files leave the review with no
   REVIEW.md rule. Only the Security facet reads a lockfile. */
describe("the default skips leave machine-written files out of the review", () => {
  const read = (file: string) => fs.readFileSync(file, "utf8");

  it("a lockfile leaves every facet but Security, and the summary can name it", () => {
    const run = prepare({ files: ["src/a.ts", "pnpm-lock.yaml"] });
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.paths.remaining).toEqual(["src/a.ts"]);
    expect(run.written.paths.security_only).toEqual([{ path: "pnpm-lock.yaml", rule: "pnpm-lock.yaml" }]);
    expect(run.written.every_path_skipped).toBe(false);
    expect(read(run.written.bundle.diff)).toBe("diff --git a/src/a.ts b/src/a.ts\n");
  });

  it("the Security facet gets the lockfile in a diff of its own", () => {
    const run = prepare({ files: ["src/a.ts", "pnpm-lock.yaml"] });
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.triage.selected).toContain("Security");
    expect(read(run.written.bundle.lockfile_diff)).toBe("diff --git a/pnpm-lock.yaml b/pnpm-lock.yaml\n");
    expect(run.written.bundle.files).not.toHaveProperty("pnpm-lock.yaml");
  });

  it("a pull request of lockfiles only selects the Security facet alone", () => {
    const run = prepare({ files: ["pnpm-lock.yaml", "go.sum"], body: "Closes #9\n\n## Test plan\n\n- CI" });
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.every_path_skipped).toBe(false);
    expect(run.written.triage.selected).toEqual(["Security"]);
  });

  it("a pull request of snapshot files only skips every path", () => {
    const run = prepare({ files: ["src/__snapshots__/a.test.ts.snap", "ui/button.snap"] });
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.every_path_skipped).toBe(true);
    expect(run.written.triage.selected).toEqual([]);
    expect(run.written.paths.default_skipped).toEqual([
      { path: "src/__snapshots__/a.test.ts.snap", section: "Snapshot files", rule: "__snapshots__" },
      { path: "ui/button.snap", section: "Snapshot files", rule: "*.snap" },
    ]);
  });

  it("REVIEW.md can replace the lockfile list with an empty list", () => {
    const run = prepare({
      files: ["pnpm-lock.yaml"],
      reviewMd: "## Review defaults\n\n### Lockfiles\n\n- None\n",
    });
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.paths.remaining).toEqual(["pnpm-lock.yaml"]);
    expect(run.written.paths.security_only).toEqual([]);
    expect(run.written.triage.selected).toEqual(["Correctness", "Security", "Quality"]);
    expect(read(run.written.bundle.diff)).toContain("pnpm-lock.yaml");
  });

  it("a nit cap of None stops the script", () => {
    const run = prepare({ reviewMd: "## Review defaults\n\n### Nit cap\n\n- None\n" });
    expect(run.status).toBe(2);
    expect(run.stderr).toContain("Nit cap");
    expect(run.written).toBeNull();
  });

  it("a defaults file with other lists changes which paths are skipped", () => {
    const run = prepare(
      { files: ["src/a.ts", "deps.lock", "pnpm-lock.yaml", "out/x.golden", "s/__golden__/y.txt"] },
      ["--defaults", defaultsFile()],
    );
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.paths.security_only.map((s: { path: string }) => s.path)).toEqual(["deps.lock"]);
    expect(run.written.paths.remaining).toEqual(["src/a.ts", "pnpm-lock.yaml"]);
  });
});

/* Issue #631: a summary records the head commit it reviewed, and the next
   review examines only the commits after it. */
describe("a re-review examines only the commits since the last summary", () => {
  const read = (file: string) => fs.readFileSync(file, "utf8");
  const BASE = "a0a0a0a0";
  const summary = (sha?: string) =>
    ["## Code Review Summary", "", "No blocking findings.", "", "---", "*🤖 dx-code-review · m*", ...(sha ? [`<!-- dx-code-review head: ${sha} -->`] : [])].join("\n");
  const section = (p: string, line = "+x") => `diff --git a/${p} b/${p}\n${line}\n`;
  const files = ["src/parse.ts", "src/cli.ts", "src/report.ts"];
  const fullDiff = files.map((p) => section(p, `+full ${p}`)).join("");
  const reReview = (f: Fixture = {}) =>
    prepare({
      files,
      diff: fullDiff,
      comments: [summary(BASE)],
      compare: { status: "ahead", diff: section("src/report.ts", "+new") },
      ...f,
    });

  it("a summary that records the head commit scopes the diff to the new commits and the files of open skill threads", () => {
    const run = reReview({ threads: [{ resolved: false, path: "src/cli.ts", body: "y\n*🤖 dx-code-review · m*" }] });
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.scope).toMatchObject({ mode: "incremental", base_sha: BASE, head_sha: "abc123" });
    const diff = read(run.written.bundle.diff);
    expect(diff).toContain("+new");
    expect(diff, "the file of the open skill thread is not in the diff").toContain("+full src/cli.ts");
    expect(diff, "a file that only earlier commits changed is in the diff").not.toContain("src/parse.ts");
    expect(run.written.bundle.base_sha).toBe(BASE);
  });

  it("the newest summary that records a head commit sets the base", () => {
    const run = reReview({ comments: [summary("b1b1b1b1"), "a human comment", summary(BASE)] });
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.scope.base_sha).toBe(BASE);
    expect(run.calls.find((c) => c.includes("compare/"))).toContain(`${BASE}...abc123`);
  });

  it("a section of the new commits outside the pull request's files stays out of the diff", () => {
    const run = reReview({ compare: { status: "ahead", diff: section("src/report.ts", "+new") + section("main/only.ts") } });
    expect(run.status, run.stderr).toBe(0);
    expect(read(run.written.bundle.diff)).toContain("+new");
    expect(read(run.written.bundle.diff)).not.toContain("main/only.ts");
  });

  it("the bundle holds every file of the pull request at the head commit, so a search finds what earlier commits added", () => {
    const run = reReview({ compare: { status: "ahead", diff: section("src/parse.ts", "+new") } });
    expect(run.status, run.stderr).toBe(0);
    expect(read(run.written.bundle.diff)).not.toContain("src/cli.ts");
    expect(Object.keys(run.written.bundle.files)).toEqual(expect.arrayContaining(files));
  });

  it("the full diff stays in the bundle for the Contract facet", () => {
    const run = reReview({ body: "Closes #7" });
    expect(run.status, run.stderr).toBe(0);
    expect(read(run.written.bundle.full_diff)).toBe(fullDiff);
    expect(read(run.written.bundle.diff)).not.toBe(fullDiff);
    expect(run.written.triage.selected).toContain("Contract");
  });

  it("new commits that change only Markdown run no Security or Quality facet", () => {
    const run = reReview({
      files: [...files, "README.md"],
      body: "Closes #7",
      compare: { status: "ahead", diff: section("README.md") },
    });
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.triage.selected).toEqual(["Contract", "Correctness"]);
  });

  it("a first review examines the full diff and runs no compare", () => {
    const run = reReview({ comments: [] });
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.scope).toMatchObject({ mode: "full", reason: "first_review", base_sha: null });
    expect(read(run.written.bundle.diff)).toBe(fullDiff);
    expect(run.calls.filter((c) => c.includes("compare/"))).toEqual([]);
  });

  it.each([
    ["a compare that has diverged", { compare: { status: "diverged" } }],
    ["a compare that is behind", { compare: { status: "behind" } }],
    ["a recorded commit the forge no longer has", { fail: { compare: "gh: Not Found (HTTP 404)" } }],
  ])("%s gets the full diff, and the scope says the commit is not in the history", (_name, f) => {
    const run = reReview(f);
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.scope).toMatchObject({ mode: "full", reason: "not_in_history", base_sha: BASE });
    expect(read(run.written.bundle.diff)).toBe(fullDiff);
  });

  it("a failed compare gets the full diff and records the error", () => {
    const run = reReview({ fail: { compare_diff: "gh: Server Error (HTTP 500)" } });
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.scope).toMatchObject({ mode: "full", reason: "compare_failed" });
    expect(run.written.scope.error).toContain("(HTTP 500)");
    expect(read(run.written.bundle.diff)).toBe(fullDiff);
  });

  it.each([
    ["a summary with no recorded head commit", [summary()]],
    ["a head marker quoted in a reply", [`> <!-- dx-code-review head: ${BASE} -->`]],
  ])("%s gets the full diff", (_name, comments) => {
    const run = reReview({ comments });
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.scope.mode).toBe("full");
    expect(run.written.scope.reason).toBe(comments[0].startsWith(">") ? "first_review" : "no_recorded_head");
    expect(read(run.written.bundle.diff)).toBe(fullDiff);
  });

  it("a head commit that the summary already records is unchanged, and fetches no diff", () => {
    const run = reReview({ comments: [summary("abc123")] });
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.scope).toMatchObject({ mode: "unchanged", base_sha: "abc123" });
    expect(run.calls.filter((c) => c.startsWith("pr diff") || c.includes("compare/"))).toEqual([]);
  });

  it("--full examines the full diff whatever the summary records", () => {
    const run = prepare(
      { files, diff: fullDiff, comments: [summary(BASE)], compare: { status: "ahead", diff: section("src/report.ts") } },
      ["--full"],
    );
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.scope).toMatchObject({ mode: "full", reason: "requested" });
    expect(read(run.written.bundle.diff)).toBe(fullDiff);
    expect(run.calls.filter((c) => c.includes("compare/"))).toEqual([]);
  });
});

/* Issue #633: a `CI coverage` section in REVIEW.md names the checklist items
   that a CI check covers, and an item whose check passed at the head commit
   does not run. */
describe("CI coverage skips the checklist items that a passed check covers", () => {
  const declared = "## CI coverage\n\n- `typecheck` covers `Unresolved reference` and `Type coercion`\n";
  const covered = {
    item: "Unresolved reference",
    facet: "Correctness",
    angle: "Line-by-line",
    check: "typecheck",
  };
  const withChecks = (checks: { name: string; bucket: string }[], reviewMd = declared) =>
    prepare({ reviewMd, checks });

  it("an item that a passed check covers is recorded with its facet and angle", () => {
    const run = withChecks([{ name: "typecheck", bucket: "pass" }]);
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.ci.checks).toBe("listed");
    expect(run.written.ci.covered).toEqual(
      expect.arrayContaining([covered, { ...covered, item: "Type coercion" }]),
    );
    expect(run.calls.find((c) => c.startsWith("pr checks"))).toContain("--repo acme/widgets");
  });

  it("a pending check leaves its items in, names the check, and does not wait for it", () => {
    const run = withChecks([{ name: "typecheck", bucket: "pending" }]);
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.ci.covered).toEqual([]);
    expect(run.written.ci.pending).toEqual(["typecheck"]);
    const checks = run.calls.filter((c) => c.startsWith("pr checks"));
    expect(checks).toHaveLength(1);
    expect(checks[0]).not.toContain("--watch");
  });

  it("a repository with no CI coverage section covers no item, whatever passed", () => {
    const run = withChecks([{ name: "typecheck", bucket: "pass" }], "## Skip\n- `vendor/**`\n");
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.ci.checks).toBe("listed");
    expect(run.written.ci.covered).toEqual([]);
  });

  it("a request with no checks is recorded as having none, and covers no item", () => {
    const run = prepare({ reviewMd: declared });
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.ci.checks).toBe("none");
    expect(run.written.ci.covered).toEqual([]);
  });

  it("a failed check is recorded with the items it covers, apart from the covered items", () => {
    const run = withChecks([
      { name: "typecheck", bucket: "fail" },
      { name: "lint", bucket: "pass" },
    ]);
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.ci.failed).toEqual([
      {
        check: "typecheck",
        items: [
          { item: "Unresolved reference", facet: "Correctness", angle: "Line-by-line" },
          { item: "Type coercion", facet: "Correctness", angle: "Line-by-line" },
        ],
      },
    ]);
    expect(run.written.ci.covered).toEqual([]);
  });

  it("a declared check that the request does not list leaves its items in, and is named", () => {
    const run = withChecks([{ name: "lint", bucket: "pass" }]);
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.ci.covered).toEqual([]);
    expect(run.written.ci.not_run).toEqual(["typecheck"]);
  });

  it.each(["skipping", "cancel"])("a check whose bucket is %s did not run, so its items stay in", (bucket) => {
    const run = withChecks([{ name: "typecheck", bucket }]);
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.ci.covered).toEqual([]);
    expect(run.written.ci.not_run).toEqual(["typecheck"]);
  });

  it("an item name that no angle reference contains covers nothing, and is named", () => {
    const run = withChecks(
      [{ name: "typecheck", bucket: "pass" }],
      "## CI coverage\n\n- `typecheck` covers `Unresolved import`\n",
    );
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.ci.covered).toEqual([]);
    expect(run.written.ci.unknown_items).toEqual([{ check: "typecheck", item: "Unresolved import" }]);
  });

  it("a checks list that gh prints before it exits 8 for a pending check is still read", () => {
    const run = prepare({ reviewMd: declared, checks: [{ name: "typecheck", bucket: "pending" }], checksExit: 8 });
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.ci.checks).toBe("listed");
    expect(run.written.ci.pending).toEqual(["typecheck"]);
  });

  it("a gh checks call that fails for another reason covers no item and records the error", () => {
    const run = prepare({ reviewMd: declared, fail: { checks: "gh: Resource not accessible by integration (HTTP 403)" } });
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.ci.checks).toBe("unread");
    expect(run.written.ci.error).toContain("(HTTP 403)");
    expect(run.written.ci.covered).toEqual([]);
  });
});

/* Issue #634: a small pull request that changes no high-risk path gets one
   short review pass in place of the facet subagents. */
describe("the prepass decides whether one pass replaces the facets", () => {
  const small = (f: Fixture = {}) => prepare({ files: ["src/a.ts"], changes: { "src/a.ts": [120, 30] }, ...f });

  it("a pull request under the line limit with no high-risk path is eligible", () => {
    const run = small();
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.one_pass).toEqual({ eligible: true, lines: 150, line_limit: 200, high_risk: [] });
  });

  it("a pull request with changed lines equal to the line limit is not eligible", () => {
    const run = small({ changes: { "src/a.ts": [150, 50] } });
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.one_pass).toMatchObject({ eligible: false, lines: 200, line_limit: 200 });
  });

  it("counts the lines that remain after the REVIEW.md and the default skips", () => {
    const run = prepare({
      files: ["src/a.ts", "vendor/x.js", "pnpm-lock.yaml", "src/__snapshots__/a.snap"],
      changes: { "src/a.ts": [8, 2], "vendor/x.js": [500, 0], "pnpm-lock.yaml": [900, 40], "src/__snapshots__/a.snap": [300, 0] },
      reviewMd: "## Skip\n- `vendor/**`\n",
    });
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.one_pass).toMatchObject({ eligible: true, lines: 10 });
  });

  it.each([
    ["src/auth/token.ts", "auth"],
    ["src/components/LoginForm.tsx", "login"],
    ["src/session_store.go", "session"],
    ["db/migrations/0001_users.sql", "migrations"],
    ["src/billing-api.ts", "billing"],
    [".github/workflows/ci.yml", ".github/workflows/**"],
    ["Dockerfile", "Dockerfile"],
    ["infra/main.tf", "*.tf"],
    ["package.json", "package.json"],
  ])("a small pull request that changes %s is not eligible, and names the rule", (file, rule) => {
    const run = prepare({ files: ["src/a.ts", file] });
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.one_pass).toMatchObject({ eligible: false, high_risk: [{ path: file, rule }] });
  });

  it("a word inside a longer word is not a high-risk match", () => {
    const run = prepare({ files: ["src/author.ts", "src/sessions-view/list.ts"] });
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.one_pass).toMatchObject({ eligible: true, high_risk: [] });
  });

  it("a REVIEW.md line limit of 50 makes a pull request of 80 changed lines not eligible", () => {
    const run = small({
      changes: { "src/a.ts": [60, 20] },
      reviewMd: "## Review defaults\n\n### Line limit\n\n- `50`\n",
    });
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.one_pass).toMatchObject({ eligible: false, lines: 80, line_limit: 50 });
  });

  it("REVIEW.md can replace the high-risk words and keep the default globs", () => {
    const run = prepare({
      files: ["src/tenant/a.ts", "src/auth/b.ts", "Dockerfile"],
      reviewMd: "## Review defaults\n\n### High-risk paths\n\n- Words: `tenant`\n",
    });
    expect(run.status, run.stderr).toBe(0);
    expect(run.written.one_pass.high_risk).toEqual([
      { path: "src/tenant/a.ts", rule: "tenant" },
      { path: "Dockerfile", rule: "Dockerfile" },
    ]);
  });

  it("a line limit that is not a whole number stops the script", () => {
    const run = prepare({ reviewMd: "## Review defaults\n\n### Line limit\n\n- `small`\n" });
    expect(run.status).toBe(2);
    expect(run.stderr).toContain("Line limit");
    expect(run.stderr).toContain("small");
    expect(run.written).toBeNull();
  });
});
