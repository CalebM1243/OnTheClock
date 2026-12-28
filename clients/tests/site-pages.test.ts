/**
 * The site's pages keep their addresses when the menu is regrouped: every address the
 * build has served so far still has its page and its build input, and each is reached
 * from the home page in at most two taps (the menu or footer, then the section's row).
 * Also: only one component holds the access-key wording.
 */
import { existsSync, readFileSync, readdirSync, statSync } from "node:fs";
import { join, resolve } from "node:path";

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
  "/app/guide/",
  "/app/keepers/",
  "/app/league/",
  "/app/practice/",
  "/app/privacy/",
  "/app/rewind/",
  "/app/scouting/",
  "/app/stats/",
  "/app/strategies/",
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
    const reachable = new Set([...menu, ...rows, ...footer, SITE_ACCOUNT.href]);
    for (const address of TODAYS_ADDRESSES) expect(reachable.has(address), address).toBe(true);
    // The row of a section is reached from a menu link that is itself one of its pages.
    for (const s of SITE_PAGES) expect(s.pages.map((p) => p.href)).toContain(s.href);
  });

  it("has every named page in exactly one section, or the footer", () => {
    for (const p of ALL_PAGES) {
      const inFooter = SITE_FOOTER.some((f) => f.href === p.href);
      expect(sectionOf(p.page) !== null || inFooter || p === SITE_ACCOUNT, p.href).toBe(true);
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
    // 17 pages draw the shared header: every page of the site but the three script-free ones
    // (the 13th is the extension page, /app/extension/, reached from the "no league" texts;
    // the 14th is the handcuffs page, reached from a search engine;
    // the 15th is the public guillotine calculator, /app/guillotine/, reached from a search;
    // the 16th is the report form, /app/problem/, reached from every footer;
    // the 17th is the practice page again, over a finished draft; the 18th is What's new,
    // /app/new/; the 19th is Everything and the 20th the draft class).
    expect(seen).toHaveLength(20);
  });
});
