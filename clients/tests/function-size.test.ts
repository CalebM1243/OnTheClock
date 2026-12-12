// @vitest-environment node
/**
 * New functions stay small: a complexity of at most 15 (ESLint's `complexity`, the
 * number of paths through a function) and at most 80 lines, blank lines and comments
 * not counted (`max-lines-per-function`).
 *
 * The functions already past a limit when it came in (December 2026) are in `KNOWN`
 * with what they measured then. They may shrink, split or go, never grow, and a
 * function not listed may not pass a limit at all. A line left behind for a function
 * that is now small, or gone, fails nothing; take it out when you split one up.
 *
 * When this fails, split the function it names. Raising a number in `KNOWN` instead
 * is a choice to make in the open, with the reason in the PR. (The backend has the
 * same check: backend/tests/unit/test_function_size.py.)
 */
import { fileURLToPath } from "node:url";

import { ESLint } from "eslint";
import tseslint from "typescript-eslint";
import { describe, expect, it } from "vitest";

type Rule = "complexity" | "max-lines-per-function";

const LIMITS: Record<Rule, number> = { complexity: 15, "max-lines-per-function": 80 };

const KNOWN: Readonly<Record<string, Partial<Record<Rule, number>>>> = {
  "src/core/messages.ts::encodeHello": { complexity: 18 },
  "src/core/view.ts::adviceView": { complexity: 29, "max-lines-per-function": 102 },
  "src/core/view.ts::buildView": { complexity: 25 },
  "src/core/view.ts::clockView": { complexity: 23 },
  "src/core/view.ts::connectionView": { complexity: 17 },
  "src/core/view.ts::opponentsView": { complexity: 28 },
  "src/dashboard/app.tsx::App": { "max-lines-per-function": 91 },
  "src/dashboard/app.tsx::loadRemembered": { complexity: 16 },
  "src/demo/scenario.ts::demoAdvice": { "max-lines-per-function": 93 },
  "src/demo/scenario.ts::demoSnapshot": { "max-lines-per-function": 127 },
  "src/extension/espn-relay.ts::flush": { complexity: 20 },
  "src/extension/espn-relay.ts::readCaptureMessage": { complexity: 23 },
  "src/ui/Panel.tsx::Panel": { complexity: 31, "max-lines-per-function": 155 },
};

const ROOT = fileURLToPath(new URL("..", import.meta.url));

function linter(): ESLint {
  return new ESLint({
    cwd: ROOT,
    overrideConfigFile: true,
    overrideConfig: [
      { ignores: ["src/core/api.gen.ts"] },
      {
        files: ["**/*.ts", "**/*.tsx"],
        languageOptions: {
          parser: tseslint.parser,
          parserOptions: { ecmaFeatures: { jsx: true } },
        },
        rules: {
          complexity: ["error", LIMITS.complexity],
          "max-lines-per-function": [
            "error",
            { max: LIMITS["max-lines-per-function"], skipBlankLines: true, skipComments: true },
          ],
        },
      },
    ],
  });
}

const MEASURED: Record<Rule, RegExp> = {
  complexity: /has a complexity of (\d+)\./,
  "max-lines-per-function": /has too many lines \((\d+)\)\./,
};

type Found = Record<string, Partial<Record<Rule, number>>>;

/** Every function past a limit, as `{"path::name": {rule: value}}`. */
function found(results: readonly ESLint.LintResult[]): Found {
  const out: Found = {};
  for (const result of results) {
    const path = result.filePath.slice(ROOT.length).replaceAll("\\", "/");
    for (const message of result.messages) {
      const rule = message.ruleId as Rule | null;
      if (rule === null || !(rule in MEASURED)) {
        throw new Error(`${path}:${String(message.line)}: ${message.message}`);
      }
      const value = MEASURED[rule].exec(message.message)?.[1];
      if (value === undefined) throw new Error(`unreadable: ${message.message}`);
      const name = /'([^']+)'/.exec(message.message)?.[1] ?? "(anonymous)";
      const key = `${path}::${name}`;
      // Unnamed arrow functions all share one name: the largest counts, so a small one
      // can't hide a big one.
      out[key] = { ...out[key], [rule]: Math.max(Number(value), out[key]?.[rule] ?? 0) };
    }
  }
  return out;
}

/** What breaks the limits, one line each. */
function tooLarge(measured: Found): string[] {
  const problems: string[] = [];
  for (const key of Object.keys(measured).sort()) {
    for (const rule of Object.keys(LIMITS) as Rule[]) {
      const value = measured[key]?.[rule];
      if (value === undefined) continue;
      const known = KNOWN[key]?.[rule];
      const allowed = known ?? LIMITS[rule];
      if (value <= allowed) continue;
      const what = rule === "complexity" ? "complexity" : "lines";
      problems.push(
        known === undefined
          ? `${key}: ${what} ${String(value)}, the limit is ${String(allowed)}: split it`
          : `${key}: ${what} ${String(value)}, it was ${String(allowed)}: it may not grow`,
      );
    }
  }
  return problems;
}

describe("function size", () => {
  it("keeps every function in src within its limits", async () => {
    const results = await linter().lintFiles(["src/**/*.ts", "src/**/*.tsx"]);
    expect(results.length).toBeGreaterThan(20);
    expect(tooLarge(found(results))).toEqual([]);
  }, 60_000);

  it("sees large functions and names them, so the check above can't pass by measuring nothing", async () => {
    const branches = Array.from(
      { length: 16 },
      (_, n) => `  if (x === ${String(n)}) return ${String(n)};`,
    );
    const lines = Array.from({ length: 81 }, (_, n) => `  const y${String(n)} = ${String(n)};`);
    const code = [
      "export function branchy(x: number): number {",
      ...branches,
      "  return -1;",
      "}",
      "export const long = (): void => {",
      ...lines,
      "};",
    ].join("\n");
    const results = await linter().lintText(code, { filePath: `${ROOT}src/size-check.ts` });
    const measured = found(results);
    expect(measured).toEqual({
      "src/size-check.ts::branchy": { complexity: 17 },
      "src/size-check.ts::(anonymous)": { "max-lines-per-function": 83 },
    });
    expect(tooLarge(measured)).toEqual([
      "src/size-check.ts::(anonymous): lines 83, the limit is 80: split it",
      "src/size-check.ts::branchy: complexity 17, the limit is 15: split it",
    ]);
  }, 60_000);

  it("counts the larger of two functions with one name", async () => {
    // The larger comes first: keeping the last one measured would hide it.
    const arrow = (paths: number) =>
      [
        "export const f = (x: number): number => {",
        ...Array.from(
          { length: paths },
          (_, n) => `  if (x === ${String(n)}) return ${String(n)};`,
        ),
        "  return -1;",
        "};",
      ].join("\n");
    const code = [arrow(17), arrow(16).replace("const f", "const g")].join("\n");
    const results = await linter().lintText(code, { filePath: `${ROOT}src/size-check.ts` });
    expect(found(results)).toEqual({ "src/size-check.ts::(anonymous)": { complexity: 18 } });
  }, 60_000);

  it("lets a known function shrink but not grow", () => {
    const key = "src/ui/Panel.tsx::Panel";
    expect(tooLarge({ [key]: { complexity: 31, "max-lines-per-function": 10 } })).toEqual([]);
    expect(tooLarge({ [key]: { complexity: 32 } })).toEqual([
      `${key}: complexity 32, it was 31: it may not grow`,
    ]);
  });
});
