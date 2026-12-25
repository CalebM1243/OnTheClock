// @vitest-environment node
import { readdirSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

const CLIENTS = fileURLToPath(new URL("..", import.meta.url));
const SKIP = new Set(["node_modules", "dist", "coverage", "test-results"]);
/** An import names these without their ending, so `Recap.tsx` and `recap.ts` collide too. */
const MODULE = /\.(tsx?|jsx?|mjs|cjs)$/i;

/** Names that Windows (and a Mac) can't tell apart, among the files of one folder. */
function clashes(paths: string[]): string[][] {
  const seen = new Map<string, Set<string>>();
  const note = (key: string, name: string) => seen.set(key, (seen.get(key) ?? new Set()).add(name));
  for (const path of paths) {
    note(`file ${path.toLowerCase()}`, path);
    if (MODULE.test(path)) {
      const stem = path.replace(MODULE, "");
      note(`import ${stem.toLowerCase()}`, stem);
    }
  }
  return [...seen.values()].filter((names) => names.size > 1).map((names) => [...names].sort());
}

function files(folder: string): string[] {
  return readdirSync(folder, { withFileTypes: true }).flatMap((entry) => {
    const path = join(folder, entry.name);
    if (!entry.isDirectory()) return [path];
    return SKIP.has(entry.name) ? [] : files(path);
  });
}

describe("file names", () => {
  it("finds names that differ only by case", () => {
    expect(clashes(["a/Recap.tsx", "a/recap.ts"])).toEqual([["a/Recap", "a/recap"]]);
    expect(clashes(["a/Logo.svg", "a/logo.svg"])).toEqual([["a/Logo.svg", "a/logo.svg"]]);
  });

  it("allows the same name in two folders, or with two endings", () => {
    expect(clashes(["a/Recap.tsx", "b/recap.ts", "a/run.mjs", "a/run.d.mts"])).toEqual([]);
    expect(clashes(["a/theme.ts", "a/theme.css", "a/Theme.css"])).toEqual([
      ["a/Theme.css", "a/theme.css"],
    ]);
  });

  it("has none in the clients folder", () => {
    expect(clashes(files(CLIENTS))).toEqual([]);
  });
});
