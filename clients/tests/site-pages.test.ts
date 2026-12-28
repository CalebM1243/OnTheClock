/**
 * The site's pages keep their addresses when the menu is regrouped: every address the
 * build has served so far still has its page and its build input, and each is reached
 * from the home page in at most two taps (the menu or footer, then the section's row).
 * Also: only one component holds the access-key wording.
 */
import { existsSync, readFileSync, readdirSync, statSync } from "node:fs";
import { join, resolve } from "node:path";

import { describe, expect, it } from "vitest";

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
  const config = readFileSync(resolve("vite.dashboard.config.ts"), "utf8");
  it.each(TODAYS_ADDRESSES)("%s still has its page and build input", (address) => {
    const dir = folder(address);
    const file = resolve("src/dashboard", dir, "index.html");
    expect(existsSync(file), `${file} is missing`).toBe(true);
    const input = dir === "" ? 'resolve(root, "index.html")' : `resolve(root, "${dir}index.html")`;
    expect(config, `vite.dashboard.config.ts lost ${address}`).toContain(input);
  });

  it("are all in the menu, its rows or the footer, in at most two taps from the menu", () => {
    const menu = SITE_PAGES.map((s) => s.href);
    const rows = SITE_PAGES.filter((s) => s.pages.length > 1).flatMap((s) =>
      s.pages.map((p) => p.href),
    );
    const footer = SITE_FOOTER.map((f) => f.href);
    const reachable = new Set([...menu, ...rows, ...footer, SITE_ACCOUNT.href]);
    for (const address of TODAYS_ADDRESSES) expect(reachable.has(address), address).toBe(true);
    // The row of a section is reached from a menu link that is itself one of its pages.
    for (const s of SITE_PAGES) expect(s.pages.map((p) => p.href)).toContain(s.href);
  });

  it("has every named page in exactly one section, or the footer", () => {
    for (const p of ALL_PAGES) {
      const inFooter = SITE_FOOTER.some((f) => f.href === p.href);
      // What your scoring changes (#2138) is linked from the Board: Prep's row is full.
      const fromBoard = p.page === "scoring";
      const placed = sectionOf(p.page) !== null || inFooter || p === SITE_ACCOUNT || fromBoard;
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

describe("every page's header", () => {
  it("names a page the menu knows (or none, for the account page)", () => {
    const known = new Set<string>(ALL_PAGES.map((p) => p.page));
    const seen: string[] = [];
    const walk = (dir: string): void => {
      for (const name of readdirSync(dir)) {
        const path = join(dir, name);
        if (statSync(path).isDirectory()) walk(path);
        else if (/\.tsx$/.test(name) && name !== "first-screen.tsx") {
          const text = readFileSync(path, "utf8");
          for (const m of text.matchAll(/<PageHeader\s+page=\{?(?:"([a-z]+)"|(null))\}?/g)) {
            const page = m[1] ?? "null";
            seen.push(`${path}: ${page}`);
            expect(page === "null" || known.has(page), `${path} uses PageHeader page=${page}`).toBe(
              true,
            );
          }
        }
      }
    };
    walk(resolve("src"));
    // 19 pages draw the shared header: every page of the site but the three script-free ones
    // Every page of the site draws the shared header but the three script-free ones.
    expect(seen).toHaveLength(28);
    // 17 pages draw the shared header: every page of the site but the three script-free ones
    // (the 13th is the extension page, /app/extension/, reached from the "no league" texts;
    // the 14th is the handcuffs page, reached from a search engine;
    // the 15th is the public guillotine calculator, /app/guillotine/, reached from a search;
    // the 16th is the report form, /app/problem/, reached from every footer;
    // the 17th is the practice page again, over a finished draft; the 18th is What's new,
    // /app/new/; the 19th is a shared week recap, /app/recap/).
    // /app/new/; the 19th is defenses and kickers ahead, /app/streamers/).
    expect(seen).toHaveLength(19);
    // /app/new/; the 19th is "Who to start", /app/start/, reached from search and the League
    // page of someone with no league; the 20th is Touchdown luck, /app/touchdowns/, reached
    // from search; the 21st, /app/moves/, from the League page once a season is over).
    expect(seen).toHaveLength(21);
    // /app/new/; the 19th is the rankings, /app/rankings/, reached from every footer).
    expect(seen).toHaveLength(19);
    // /app/new/; the 19th is the rankings, /app/rankings/, reached from every footer;
    // the 20th is how long he is out, /app/how-long-out/).
    expect(seen).toHaveLength(20);
  });
});
