/**
 * The colour script that goes inline in every page's head (src/site/theme-init.js) and
 * the content security policy that allows it by its hash (backend api/web.py). One shared
 * file, compared from both sides (the backend's test_web.py does the same).
 */
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import { themeInitHash, themeInitScript, withThemeInit } from "../scripts/theme-init-plugin.mjs";

const root = join(__dirname, "..", "..");
const script = readFileSync(join(__dirname, "..", "src/site/theme-init.js"), "utf8").trim();

/** What the script puts on `<html>` in a browser with this much kept. */
function marks(kept: Readonly<Record<string, string>>, throws = false): Map<string, string> {
  const attrs = new Map<string, string>();
  const fake = {
    localStorage: {
      length: Object.keys(kept).length,
      key: (i: number): string | null => Object.keys(kept)[i] ?? null,
      getItem: (key: string): string | null => {
        if (throws) throw new Error("blocked");
        return kept[key] ?? null;
      },
    },
    document: { documentElement: { setAttribute: (k: string, v: string) => attrs.set(k, v) } },
  };
  // eslint-disable-next-line @typescript-eslint/no-implied-eval -- runs the repo's own file
  new Function("localStorage", "document", script)(fake.localStorage, fake.document);
  return attrs;
}

const run = (stored: string | null, throws = false): string | null =>
  marks(stored === null ? {} : { "ontheclock.theme.v1": stored }, throws).get("data-theme") ?? null;

describe("theme-init.js", () => {
  it("is what the CSP allows, by its SHA-256 hash", () => {
    const web = readFileSync(join(root, "backend/src/ontheclock/api/web.py"), "utf8");
    const hash = /THEME_INIT_HASH = "(sha256-[^"]+)"/.exec(web)?.[1];
    const mine = `sha256-${createHash("sha256").update(script).digest("base64")}`;
    expect(hash).toBe(mine);
    expect(themeInitHash()).toBe(mine);
    expect(themeInitScript()).toBe(script);
  });

  it("sets data-theme only for the two known words", () => {
    expect(run("light")).toBe("light");
    expect(run("dark")).toBe("dark");
    expect(run("purple")).toBeNull();
    expect(run("")).toBeNull();
    expect(run(null)).toBeNull();
  });

  it("marks a browser that has used the app, not one that only chose its colors", () => {
    const known = (kept: Record<string, string>): boolean => marks(kept).has("data-known");
    expect(known({ "ontheclock.theme.v1": "dark", "ontheclock.league.v1": "{}" })).toBe(true);
    expect(known({ "ontheclock.dashboard.v1": "{}" })).toBe(true);
    expect(known({ "ontheclock.theme.v1": "dark" })).toBe(false);
    expect(known({ "ontheclock.league.v1": "", other: "x" })).toBe(false);
    expect(known({})).toBe(false);
  });

  it("does nothing, and does not throw, when storage is blocked", () => {
    expect(run("dark", true)).toBeNull();
  });

  it("goes inline right after the character set, first in the head", () => {
    const page = withThemeInit(
      '<html><head><meta charset="utf-8" /><title>x</title></head></html>',
    );
    expect(page).toContain(`<meta charset="utf-8" />\n<script>${script}</script><title>`);
    expect(page.match(/<script>/g)?.length).toBe(1);
  });

  it("is small", () => {
    expect(script.length).toBeLessThan(350);
  });
});
