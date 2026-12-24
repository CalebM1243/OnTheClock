/**
 * Public text keeps to docs/CLAIMS.md: no promise our tests didn't show. Reads every
 * page under src/dashboard, the page code, the Chrome listing, the README and the data
 * the Stats and Strategies pages show, and fails on a short list of phrases.
 */
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, resolve } from "node:path";

import { describe, expect, it } from "vitest";

const ROOT = resolve(import.meta.dirname, "../..");
const BANNED = [
  "guaranteed",
  "beats the experts",
  "win your league",
  "proven to win",
  "twice as many titles",
  "trained on 100,000",
  "trained on 99,430",
  "built for dynasty and keeper",
  "playoff odds for every espn",
  "for your exact league",
];

/** Wordings docs/CLAIMS.md allows although they contain a banned phrase: a purpose, not a
 * result, and the question the FAQ answers. Nothing else with "win your league" passes. */
const ALLOWED = [
  /built to help you win your (fantasy )?(football )?league/g,
  /will it win me my league\?/g,
];

function walk(dir: string, keep: (name: string) => boolean): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (name === "node_modules" || name === "dist") return [];
    if (statSync(path).isDirectory()) return walk(path, keep);
    return keep(name) ? [path] : [];
  });
}

const FILES = [
  ...walk(join(ROOT, "clients/src"), (n) => n.endsWith(".html") || n.endsWith(".tsx")),
  join(ROOT, "docs/STORE_LISTING.md"),
  join(ROOT, "README.md"),
  join(ROOT, "backend/src/ontheclock/showcase/scoreboard.json"),
  join(ROOT, "backend/src/ontheclock/showcase/strategies.json"),
];

describe("public claims", () => {
  it("reads the pages, the listing and the data", () => {
    expect(FILES.length).toBeGreaterThan(15);
    expect(FILES.some((f) => f.endsWith("guide/index.html"))).toBe(true);
  });

  it.each(FILES.map((f) => [f.slice(ROOT.length + 1), f]))(
    "%s has no banned phrase",
    (_n, file) => {
      const text = readFileSync(file, "utf8").replace(/\s+/g, " ").toLowerCase();
      const checked = ALLOWED.reduce((t, ok) => t.replace(ok, ""), text);
      for (const phrase of BANNED) expect(checked, `"${phrase}" in ${_n}`).not.toContain(phrase);
    },
  );

  it("CLAIMS.md holds the figures the guide quotes", () => {
    const claims = readFileSync(join(ROOT, "docs/CLAIMS.md"), "utf8");
    const guide = readFileSync(join(ROOT, "clients/src/dashboard/guide/index.html"), "utf8");
    for (const figure of ["0.9 points a week", "60%"]) {
      expect(guide).toContain(figure);
      expect(claims).toContain(figure);
    }
  });
});

describe("the allowed wordings", () => {
  it("do not let a result claim through", () => {
    const strip = (t: string): string => ALLOWED.reduce((x, ok) => x.replace(ok, ""), t);
    expect(strip("built to help you win your fantasy league")).toBe("");
    expect(strip("will it win me my league?")).toBe("");
    expect(strip("proven to win your league")).toContain("win your league");
    expect(strip("it will win your league")).toContain("win your league");
  });
});
