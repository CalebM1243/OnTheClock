/** The extension's settings page can't read the site's styles (a file with its own copy):
 * its headline font, Google's button and its cards are held to the website's here (#1601). */
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import { COLOR, LIGHT } from "../src/site/tokens";
import { GOOGLE_CSS } from "../src/ui/google-button.styles";

const src = join(import.meta.dirname, "../src");
const read = (path: string): string => readFileSync(join(src, path), "utf8");
const PAGE = read("extension/options.html");
const flat = (text: string): string => text.replace(/\s+/g, " ").replaceAll("0.", ".");
const rule = (selector: string): string =>
  flat(new RegExp(`\\n {12}${selector} \\{([^}]*)\\}`).exec(PAGE)?.[1] ?? "");

describe("the settings page's look", () => {
  it("draws its headings in the headline font, from files the extension ships", () => {
    expect(PAGE).toMatch(/h1,\s+h2,\s+\.lead \{\s+font-family: var\(--ot-font-head\);/);
    const files = [...PAGE.matchAll(/url\("(fonts\/[^"]+)"\)/g)].map((m) => m[1] ?? "");
    expect(files).toHaveLength(3);
    // The headline font is the site's, copied in by the build; Google's is the extension's own.
    const kept = (file: string): string =>
      /google/i.test(file) ? `extension/${file}` : `dashboard/public/${file}`;
    for (const file of files) expect(existsSync(join(src, kept(file))), file).toBe(true);
    const build = readFileSync(join(src, "../scripts/build-extension.mjs"), "utf8");
    for (const file of files) expect(build, file).toContain(file.replace("fonts/", ""));
    for (const license of ["fonts/OFL.txt", "fonts/OFL-google-sans.txt"]) {
      expect(read(kept(license))).toContain("SIL Open Font License");
    }
  });

  it("has the website's Google button: the same mark, words, colors and font", () => {
    const mark = (text: string): string[] =>
      [...text.matchAll(/fill="(#[0-9A-F]{6})"\s+d="([^"]+)"/g)].map((m) => `${m[1]} ${m[2]}`);
    expect(mark(read("ui/GoogleButton.tsx"))).toHaveLength(4);
    expect(mark(PAGE)).toEqual(mark(read("ui/GoogleButton.tsx")));
    const button = /<button type="button" id="signin">([\s\S]*?)<\/button>/.exec(PAGE)?.[1] ?? "";
    expect(button.replace(/<[^>]+>/g, "").trim()).toBe("Sign in with Google");
    const own = rule("#signin");
    for (const same of ["border: 1px solid #747775", "background: #fff", "color: #1f1f1f"]) {
      expect(own).toContain(same);
      expect(GOOGLE_CSS).toContain(same);
    }
    expect(own).toContain('500 17px/1.43 "Google Sans Signin", Roboto, Arial, sans-serif');
    expect(own).toContain("min-height: 48px");
  });

  it("has the site's cards and buttons in dark and in both light copies", () => {
    const values = (name: string): string[] =>
      [...PAGE.matchAll(new RegExp(`--ot-${name}:\\s*([^;]+);`, "g"))].map((m) => flat(m[1] ?? ""));
    const both = (dark: string, light: string): string[] => [dark, light, light];
    expect(values("card-shadow")).toEqual(both(COLOR.cardShadow, LIGHT.color.cardShadow));
    expect(values("btn-shadow")).toEqual(both(COLOR.btnShadow, LIGHT.color.btnShadow));
    expect(values("btn")).toEqual(both(COLOR.btn, LIGHT.color.btn));
    expect(values("line-strong")).toEqual(both(COLOR.lineStrong, LIGHT.color.lineStrong));
    expect(values("accent-bg")).toEqual(both(COLOR.accentBg, LIGHT.color.accentBg));
  });
});
