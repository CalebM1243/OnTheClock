/**
 * The site's pages keep their addresses when the menu is regrouped: every address the
 * build has served so far still has its page and its build input, and each is reached
 * from the home page in at most two taps (the menu or footer, then the section's row).
 * Also: only one component holds the access-key wording.
 */
import { existsSync, readFileSync, readdirSync, statSync } from "node:fs";
import { dirname, join, relative, resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { pageInputs } from "../scripts/pages.mjs";
import { ALL_PAGES, SITE_ACCOUNT, SITE_FOOTER, SITE_PAGES, sectionOf } from "../src/ui/SiteNav";

/** Every address of the dashboard build as of 2026-12-23, before the menu was regrouped. */
const TODAYS_ADDRESSES = [
  "/app/",
  "/app/account/",
  "/app/board/",
  "/app/cheatsheet/",
  "/app/dynasty/",
  "/app/rankings/",
  "/app/guide/",
  "/app/keepers/",
  "/app/league/",
  "/app/next-season/",
  "/app/practice/",
  "/app/privacy/",
  "/app/rewind/",
  "/app/scouting/",
  "/app/stats/",
  "/app/strategies/",
  "/app/teams/",
  "/app/terms/",
];

const folder = (address: string): string => address.replace(/^\/app\//, "");

describe("the site's addresses", () => {
  const inputs = Object.values(pageInputs());
  it.each(TODAYS_ADDRESSES)("%s still has its page and build input", (address) => {
    const file = resolve("src/dashboard", folder(address), "index.html");
    expect(existsSync(file), `${file} is missing`).toBe(true);
    expect(inputs, `the build lost ${address}`).toContain(file);
  });

  it("are all in the menu, its rows or the footer, in at most two taps from the menu", () => {
    const menu = SITE_PAGES.map((s) => s.href);
    const rows = SITE_PAGES.filter((s) => s.pages.length > 1).flatMap((s) =>
      s.pages.map((p) => p.href),
    );
    const footer = SITE_FOOTER.map((f) => f.href);
    // The Board links what Prep's full row has no place for.
    const reachable = new Set([
      ...menu,
      ...rows,
      ...footer,
      SITE_ACCOUNT.href,
      "/app/next-season/",
    ]);
    for (const address of TODAYS_ADDRESSES) expect(reachable.has(address), address).toBe(true);
    // The row of a section is reached from a menu link that is itself one of its pages.
    for (const s of SITE_PAGES) expect(s.pages.map((p) => p.href)).toContain(s.href);
  });

  it("has every named page in exactly one section, or the footer", () => {
    for (const p of ALL_PAGES) {
      const inFooter = SITE_FOOTER.some((f) => f.href === p.href);
      // The draft order draw (#2068), what your scoring changes (#2138) and the NFL schedule
      // (#2073) have room in neither row: the Board links to them, and so does search. The
      // best of the week (#2205) and score corrections (#2220) are linked from the Week
      // recap, Trending (#2199) from Waivers and Your career (#2224) from League history. The
      // playoff pool (#2221) and the NFL standings (#2210) are found by search and links; the Board
      // links to next season's picks (#2260).
      const linked = [
        "draft-order",
        "scoring",
        "schedule",
        "leaders",
        "corrections",
        "trending",
        "career",
        "next-season",
        "playoff-pool",
        "standings",
        // Who is near a milestone (#2219) is found by search.
        "milestones",
        // The survivor pool (#2238): the guide and search.
        "survivor",
        "season-values",
        // The sample league (#2533): the League page of someone with no league links to it.
        "sample",
      ].includes(p.page ?? "");
      const placed = sectionOf(p.page) !== null || inFooter || p === SITE_ACCOUNT || linked;
      expect(placed, p.href).toBe(true);
    }
  });
});

describe("the access-key form", () => {
  it("is written once", () => {
    const found: string[] = [];
    const walk = (dir: string): void => {
      for (const name of readdirSync(dir)) {
        const path = join(dir, name);
        if (statSync(path).isDirectory()) walk(path);
        else if (
          /\.tsx?$/.test(name) &&
          readFileSync(path, "utf8").includes("That key didn't work")
        )
          found.push(path.replace(/\\/g, "/"));
      }
    };
    walk(resolve("src"));
    expect(found).toEqual([resolve("src/site/KeyForm.tsx").replace(/\\/g, "/")]);
  });
});

/** Pages drawn without the shared header, on purpose: the season's cards fill the screen (the
 * header shows only when they ask to sign in), and the practice draft to try has its own. */
const NO_HEADER = ["src/dashboard/season/index.html", "src/dashboard/try/index.html"];

/** The source file an import or a script's address names, if it is one of ours. */
const sourceFile = (base: string): string | undefined =>
  [base, `${base}.ts`, `${base}.tsx`, join(base, "index.ts")].find(
    (path) => /\.(tsx?|mjs|js)$/.test(path) && existsSync(path),
  );

/** Whether a page's scripts, or anything they import, draw the shared header. */
function drawsHeader(html: string): boolean {
  const todo: string[] = [];
  const add = (from: string, address: string): void => {
    const base = address.startsWith("/")
      ? resolve(`src/dashboard${address}`)
      : resolve(dirname(from), address);
    const file = sourceFile(base);
    if (file !== undefined) todo.push(file);
  };
  for (const [, src = ""] of readFileSync(html, "utf8").matchAll(/<script[^>]*\ssrc="([^"]+)"/g)) {
    add(html, src);
  }
  const seen = new Set<string>();
  for (let file = todo.pop(); file !== undefined; file = todo.pop()) {
    if (seen.has(file)) continue;
    seen.add(file);
    const text = readFileSync(file, "utf8");
    // The sign-in gate's header is not the page's own.
    if (!file.endsWith("SignInGate.tsx") && text.includes("<PageHeader")) return true;
    for (const [, from = ""] of text.matchAll(/(?:from|import)\s*\(?\s*"(\.[^"]+)"/g)) {
      add(file, from);
    }
  }
  return false;
}

describe("every page's header", () => {
  it("names a page the menu knows (or none, for the account page)", () => {
    const known = new Set<string>(ALL_PAGES.map((p) => p.page));
    const walk = (dir: string): void => {
      for (const name of readdirSync(dir)) {
        const path = join(dir, name);
        if (statSync(path).isDirectory()) walk(path);
        else if (/\.tsx$/.test(name) && name !== "first-screen.tsx") {
          const text = readFileSync(path, "utf8");
          for (const m of text.matchAll(/<PageHeader\s+page=\{?(?:"([a-z-]+)"|(null))\}?/g)) {
            const page = m[1] ?? "null";
            expect(page === "null" || known.has(page), `${path} uses PageHeader page=${page}`).toBe(
              true,
            );
          }
        }
      }
    };
    walk(resolve("src"));
  });

  // Asked page by page, not counted: a total breaks main when two pull requests each add one.
  it("is drawn by every page of the site but those listed here", () => {
    const without = Object.values(pageInputs())
      .filter((html) => !drawsHeader(html))
      .map((html) => relative(".", html).replace(/\\/g, "/"));
    expect(without.sort()).toEqual(NO_HEADER);
  });
});
