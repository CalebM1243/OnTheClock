/** The headline font we ship (scripts/fonts-plugin.mjs, public/fonts/). */
import { statSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import { drawFirstScreens, FIRST_CSS } from "../scripts/first-screen-plugin.mjs";
import { TITLE_LETTERS, withFonts } from "../scripts/fonts-plugin.mjs";

const fonts = join(__dirname, "..", "src/dashboard/public/fonts");
const page = "<html><head><title>x</title></head><body></body></html>";

describe("the headline font", () => {
  it("is named in every page's head, relative to where the page sits", () => {
    expect(withFonts(page, "/index.html")).toContain(
      'href="./fonts/barlow-condensed-700-v1.woff2"',
    );
    const inner = withFonts(page, "/league/index.html");
    expect(inner).toContain("url(../fonts/barlow-condensed-600-v1.woff2)");
    expect(inner).toContain("font-display:swap");
    expect(inner.match(/rel="preload"/g)?.length).toBe(2);
    // Asked for first, and the drawn first screen's titles wait for it.
    expect(inner.indexOf('rel="preload"')).toBeLessThan(inner.indexOf("<title>"));
    expect(inner).toMatch(/"Barlow First"[^}]*font-display:block/);
    // So does the name beside the logo: neither changes its shape.
    expect(FIRST_CSS).toContain(':is(h1,.ot-brand-name){font-family:"Barlow First"');
  });

  it("has every letter of the drawn titles in the small cut they wait for", async () => {
    const titles = Object.values(await drawFirstScreens()).flatMap(({ html }) =>
      [...html.matchAll(/<h1[^>]*>(.*?)<\/h1>/g)].map((found) => found[1] ?? ""),
    );
    expect(titles.length).toBeGreaterThan(10);
    titles.push("Handcuff");
    const missing = Array.from(titles.join("")).filter((letter) => !TITLE_LETTERS.includes(letter));
    expect(missing).toEqual([]);
    expect(statSync(join(fonts, "barlow-condensed-title-v2.woff2")).size).toBeLessThan(4000);
    expect(statSync(join(fonts, "barlow-condensed-title-v3.woff2")).size).toBeLessThan(4000);
  });

  it("is small, and carries its license", () => {
    const size = [600, 700].reduce(
      (sum, weight) => sum + statSync(join(fonts, `barlow-condensed-${weight}-v1.woff2`)).size,
      0,
    );
    expect(size).toBeLessThan(30_000);
    expect(readFileSync(join(fonts, "OFL.txt"), "utf8")).toContain("SIL Open Font License");
  });
});
