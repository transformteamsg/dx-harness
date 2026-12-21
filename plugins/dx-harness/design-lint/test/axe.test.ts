import fs from "node:fs";
import path from "node:path";
import ts from "typescript";
import { describe, expect, it } from "vitest";
import { installedAxeRules } from "../src/engines/axe.ts";
import { installedJsxA11yRules } from "../src/engines/jsx-a11y.ts";

/* A rule names axe and jsx-a11y rules by id. A rename in a new engine version
   would silently stop a rule from finding anything, so the test fails when an
   id is missing.

   The ids are read from the source, so a new category is checked with no change
   here. Two scans feed the case:
   - every call to an engine function. A rule that wraps an engine call passes
     the ids through a parameter, and the wrapper then counts as an engine call
     too. An ids argument this scan cannot resolve fails the case, because a
     skipped call would look like a call that names only valid ids.
   - every exported table named `*_AXE_IDS` or `*_JSX_IDS`, because axeRuleWith
     in wp/b-axe.ts runs axe itself and calls no engine function. */

const SRC = path.join(import.meta.dirname, "../src");
const ENGINES = path.join(SRC, "engines");

type Engine = "axe" | "jsx-a11y";

interface Named {
  rule: string;
  where: string;
  engine: Engine;
  ids: unknown;
}

const sources = fs
  .readdirSync(SRC, { recursive: true, encoding: "utf8" })
  .filter((file) => file.endsWith(".ts"))
  .map((file) => path.join(SRC, file))
  .filter((file) => !file.startsWith(ENGINES + path.sep))
  .map((file) => ts.createSourceFile(file, fs.readFileSync(file, "utf8"), ts.ScriptTarget.Latest, true));

function where(node: ts.Node) {
  const file = node.getSourceFile();
  return `${path.relative(SRC, file.fileName)}:${file.getLineAndCharacterOfPosition(node.getStart()).line + 1}`;
}

function nameOf(fn: ts.SignatureDeclaration): string | undefined {
  if (ts.isFunctionDeclaration(fn)) return fn.name?.text;
  if (ts.isVariableDeclaration(fn.parent) && ts.isIdentifier(fn.parent.name)) return fn.parent.name.text;
  return undefined;
}

/* The function that declares the parameter, and its index, searching outwards. */
function parameterOf(id: ts.Identifier): { fn: ts.SignatureDeclaration; index: number } | undefined {
  for (let node: ts.Node = id.parent; node; node = node.parent) {
    if (!ts.isFunctionLike(node)) continue;
    const index = node.parameters.findIndex((p) => ts.isIdentifier(p.name) && p.name.text === id.text);
    if (index >= 0) return { fn: node, index };
  }
  return undefined;
}

function calls(file: ts.SourceFile): ts.CallExpression[] {
  const out: ts.CallExpression[] = [];
  const visit = (node: ts.Node) => {
    if (ts.isCallExpression(node) && ts.isIdentifier(node.expression)) out.push(node);
    ts.forEachChild(node, visit);
  };
  visit(file);
  return out;
}

const exported = new Map<string, string>();
for (const file of sources) {
  for (const statement of file.statements) {
    if (!ts.isVariableStatement(statement)) continue;
    if (!statement.modifiers?.some((m) => m.kind === ts.SyntaxKind.ExportKeyword)) continue;
    for (const declaration of statement.declarationList.declarations) {
      if (ts.isIdentifier(declaration.name)) exported.set(declaration.name.text, file.fileName);
    }
  }
}

async function engineIds() {
  const sinks = new Map<string, { engine: Engine; arg: number }>([
    ["axeRule", { engine: "axe", arg: 1 }],
    ["runAxe", { engine: "axe", arg: 1 }],
    ["jsxRule", { engine: "jsx-a11y", arg: 1 }],
    ["runJsxA11y", { engine: "jsx-a11y", arg: 2 }],
  ]);
  const named: Named[] = [];
  const unresolved: string[] = [];
  const seen = new Set<ts.CallExpression>();

  for (let grew = true; grew; ) {
    grew = false;
    for (const call of sources.flatMap(calls)) {
      const sink = sinks.get((call.expression as ts.Identifier).text);
      if (!sink || seen.has(call)) continue;
      seen.add(call);
      const arg = call.arguments[sink.arg];
      const [first] = call.arguments;
      const code = first && ts.isStringLiteral(first) ? first.text : where(call);

      if (arg && ts.isArrayLiteralExpression(arg) && arg.elements.every(ts.isStringLiteral)) {
        named.push({ rule: code, where: where(call), engine: sink.engine, ids: arg.elements.map((e) => (e as ts.StringLiteral).text) });
      } else if (arg && ts.isElementAccessExpression(arg) && ts.isIdentifier(arg.expression) && ts.isStringLiteral(arg.argumentExpression) && exported.has(arg.expression.text)) {
        const mod = await import(exported.get(arg.expression.text)!);
        const key = arg.argumentExpression.text;
        named.push({ rule: key, where: where(call), engine: sink.engine, ids: mod[arg.expression.text][key] });
      } else if (arg && ts.isIdentifier(arg) && parameterOf(arg)) {
        const { fn, index } = parameterOf(arg)!;
        const name = nameOf(fn);
        if (!name) unresolved.push(`${where(call)}: ${arg.text} is a parameter of an unnamed function`);
        else if (!sinks.has(name)) {
          sinks.set(name, { engine: sink.engine, arg: index });
          grew = true;
        }
      } else {
        unresolved.push(`${where(call)}: ${arg?.getText() ?? "no ids argument"}`);
      }
    }
  }

  const fromCalls = named.length;
  for (const [table, file] of exported) {
    const engine: Engine | undefined = table.endsWith("_AXE_IDS") ? "axe" : table.endsWith("_JSX_IDS") ? "jsx-a11y" : undefined;
    if (!engine) continue;
    const ids = (await import(file))[table] as Record<string, unknown>;
    for (const [rule, list] of Object.entries(ids)) named.push({ rule, where: table, engine, ids: list });
  }
  return { named, unresolved, fromCalls, fromTables: named.length - fromCalls };
}

describe("the engine rule ids that the rules name", () => {
  it("each id is a rule of the installed axe-core or eslint-plugin-jsx-a11y", async () => {
    const have: Record<Engine, Set<string>> = { axe: new Set(installedAxeRules()), "jsx-a11y": new Set(installedJsxA11yRules()) };
    const { named, unresolved, fromCalls, fromTables } = await engineIds();
    expect(unresolved, "an engine call whose ids this test cannot read").toEqual([]);
    expect(fromCalls, `no call to axeRule, jsxRule, runAxe, or runJsxA11y in ${SRC}`).toBeGreaterThan(0);
    expect(fromTables, `no entry in an exported *_AXE_IDS or *_JSX_IDS table in ${SRC}`).toBeGreaterThan(0);
    const wrong = named.flatMap(({ rule, where, engine, ids }) => {
      if (!Array.isArray(ids) || ids.length === 0) return [`${rule} at ${where} names no ${engine} ids`];
      return ids.filter((id) => !have[engine].has(id)).map((id) => `${rule} at ${where} names ${engine} rule ${id}, which is not installed`);
    });
    expect(wrong).toEqual([]);
  });
});
