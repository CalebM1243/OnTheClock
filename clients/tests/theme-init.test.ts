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

function run(stored: string | null, throws = false): string | null {
  const attrs = new Map<string, string>();
  const fake = {
    localStorage: {
      getItem: (): string | null => {
        if (throws) throw new Error("blocked");
        return stored;
      },
    },
    document: { documentElement: { setAttribute: (k: string, v: string) => attrs.set(k, v) } },
  };
  // eslint-disable-next-line @typescript-eslint/no-implied-eval -- runs the repo's own file
  new Function("localStorage", "document", script)(fake.localStorage, fake.document);
  return attrs.get("data-theme") ?? null;
}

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
    expect(script.length).toBeLessThan(250);
  });
});
