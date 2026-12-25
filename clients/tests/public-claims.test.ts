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

/** The words a reader sees: tags, block-quote marks at line starts and entities taken
 * out, one space between words, so a phrase can't hide in a line break or a tag. */
export function readable(raw: string): string {
  return raw
    .replace(/<[^>]*>/g, "")
    .replace(/^[ \t]*(>[ \t]*)+/gm, "")
    .replace(/&nbsp;|&#160;|\u00a0/g, " ")
    .replace(/\s+/g, " ")
    .toLowerCase();
}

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
  join(ROOT, "clients/src/extension/manifest.json"),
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
      const text = readable(readFileSync(file, "utf8"));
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

describe("the promises on the front page", () => {
  const read = (file: string): string => readFileSync(join(ROOT, file), "utf8");
  const claims = read("docs/CLAIMS.md");

  it("stand in CLAIMS.md, in the page's own words", () => {
    const front = read("clients/src/dashboard/front/FrontPage.tsx");
    for (const promise of [
      "Free. No ads, no betting offers, no card.",
      "If the connection drops, it reconnects by itself.",
      "A phone alert before kickoff, only when something needs a change. One switch covers up to ten leagues.",
    ]) {
      expect(front).toContain(promise);
      expect(readable(claims)).toContain(promise.toLowerCase());
    }
  });

  it("are still kept where CLAIMS.md says", () => {
    expect(readable(read("clients/src/dashboard/privacy/index.html"))).toContain(
      "nothing is used for advertising",
    );
    expect(readable(read("clients/src/dashboard/terms/index.html"))).toContain("free of charge");
    expect(read("backend/src/ontheclock/alerts_push/store.py")).toContain("\nMAX_LEAGUES = 10\n");
  });
});

describe("the reader of a file", () => {
  it("sees through line breaks, block quotes and tags", () => {
    expect(readable("win your\n> league")).toBe("win your league");
    expect(readable("> win\n>   your\n> league")).toBe("win your league");
    expect(readable("win <strong>your</strong> league")).toBe("win your league");
    expect(readable("win&nbsp;your league")).toBe("win your league");
  });

  it("then finds the banned phrase in each hidden form", () => {
    for (const hidden of ["win your\n> league", "win <strong>your</strong> league"]) {
      expect(readable(hidden)).toContain("win your league");
    }
  });

  it("reads the store's own manifest", () => {
    expect(FILES.some((f) => f.endsWith("extension/manifest.json"))).toBe(true);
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
