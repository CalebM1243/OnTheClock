/**
 * Only the Draft and Practice pages follow a live draft, so only they may pull in the
 * connection code (core/channel.ts, core/messages.ts). Every other page that reaches it
 * downloads it for nothing: the draft id patterns live in core/ids.ts so they need not.
 * This walks the real (not type-only) imports from each page's entry file.
 */
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join, relative, resolve } from "node:path";
import { describe, expect, it } from "vitest";

const DASHBOARD = resolve(import.meta.dirname, "../src/dashboard");
const SRC = resolve(import.meta.dirname, "../src");
const LIVE_CODE = ["core/channel.ts", "core/messages.ts"];
// The home page only starts the draft page for people who are not strangers: it loads
// boot-app.tsx on demand, so what it loads at once stays free of the connection code.
const MAY_FOLLOW_A_DRAFT = new Set(["practice/index.html"]);

/** Each page's HTML file, relative to the dashboard folder. */
function pages(dir = DASHBOARD, found: string[] = []): string[] {
  for (const name of readdirSync(dir)) {
    const full = join(dir, name);
    if (statSync(full).isDirectory()) pages(full, found);
    else if (name === "index.html") found.push(relative(DASHBOARD, full).replaceAll("\\", "/"));
  }
  return found;
}

/** The module specifiers a source file loads at once. Type-only imports are erased by the
 * build, and dynamic `import()` loads later, so neither counts. */
export function realImports(source: string): string[] {
  const found: string[] = [];
  const pattern =
    /^\s*(import|export)\s+([^;]*?)\s*from\s*["']([^"']+)["']|^\s*import\s*["']([^"']+)["']/gm;
  for (const m of source.matchAll(pattern)) {
    const clause = (m[2] ?? "").trim();
    if (m[1] !== undefined && /^(import|export)\s+type\b/.test(`${m[1]} ${clause}`)) continue;
    const names = /^\{([^}]*)\}$/.exec(clause);
    if (names !== null) {
      const parts = names[1]!
        .split(",")
        .map((s) => s.trim())
        .filter((s) => s !== "");
      if (parts.length > 0 && parts.every((s) => s.startsWith("type "))) continue;
    }
    found.push(m[3] ?? m[4]!);
  }
  return found;
}

function resolveModule(from: string, spec: string): string | null {
  if (!spec.startsWith(".")) return null;
  const base = resolve(dirname(from), spec).replace(/\.js$/, "");
  for (const candidate of [
    base,
    `${base}.ts`,
    `${base}.tsx`,
    join(base, "index.ts"),
    join(base, "index.tsx"),
  ]) {
    if (existsSync(candidate) && statSync(candidate).isFile()) return candidate;
  }
  return null;
}

/** Every source file a page loads at once, as paths under src/. */
function reachable(html: string): Set<string> {
  const page = readFileSync(join(DASHBOARD, html), "utf8");
  const queue: string[] = [];
  for (const m of page.matchAll(/<script\b[^>]*\bsrc="([^"]+)"/g)) {
    const entry = resolveModule(join(DASHBOARD, html), m[1]!);
    if (entry !== null) queue.push(entry);
  }
  return reachableFrom(queue);
}

/** Every source file loaded at once from the files in `queue`, as paths under src/. */
function reachableFrom(queue: string[]): Set<string> {
  const seen = new Set<string>();
  while (queue.length > 0) {
    const file = queue.pop()!;
    if (seen.has(file)) continue;
    seen.add(file);
    for (const spec of realImports(readFileSync(file, "utf8"))) {
      const next = resolveModule(file, spec);
      if (next !== null) queue.push(next);
    }
  }
  return new Set([...seen].map((f) => relative(SRC, f).replaceAll("\\", "/")));
}

describe("live-draft code stays off pages that do not follow a draft", () => {
  const all = pages();

  it("finds the pages and the pages that do follow a draft", () => {
    expect(all.length).toBeGreaterThanOrEqual(15);
    for (const page of MAY_FOLLOW_A_DRAFT) expect(all).toContain(page);
    // The walk itself works: the Practice page's draft panel, which comes in right after the
    // page's own code, really does reach the connection code.
    const panel = reachableFrom([join(SRC, "practice/Advice.tsx")]);
    for (const code of LIVE_CODE) expect(panel).toContain(code);
  });

  it("the home page loads the connection code only for people who are not strangers", () => {
    const home = (name: string): Set<string> => reachableFrom([join(DASHBOARD, name)]);
    // The draft page (what a returning person gets) really does reach it...
    for (const code of LIVE_CODE) expect(home("boot-app.tsx")).toContain(code);
    // ...and the front page a stranger gets does not, nor does the entry that picks between them.
    for (const code of LIVE_CODE) {
      expect(home("front/open.tsx"), `the front page reaches ${code}`).not.toContain(code);
      expect(home("main.tsx"), `the entry reaches ${code}`).not.toContain(code);
    }
  });

  for (const page of all.filter((p) => !MAY_FOLLOW_A_DRAFT.has(p))) {
    it(`${page} does not load the connection code`, () => {
      const files = reachable(page);
      const hasScript = /<script\b[^>]*\bsrc=/.test(readFileSync(join(DASHBOARD, page), "utf8"));
      // A page with a script must really be walked; the static pages have nothing to reach.
      expect(files.size > 0).toBe(hasScript);
      for (const code of LIVE_CODE) expect(files, `${page} reaches ${code}`).not.toContain(code);
    });
  }

  it("ignores type-only imports and sees real ones", () => {
    expect(realImports(`import type { A } from "./a";\nimport { type B } from "./b";`)).toEqual([]);
    expect(
      realImports(`import { x } from "./c";\nexport { y } from "./d";\nimport "./e";`),
    ).toEqual(["./c", "./d", "./e"]);
  });
});
