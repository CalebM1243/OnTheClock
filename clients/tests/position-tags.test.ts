/**
 * One position tag and one filter chip for every page (site/base.ts): the tag's text must
 * be readable on its own tint, a plain color must come before `color-mix` for older phones,
 * and no page's own styles may define a position color again.
 */
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import { SITE_CSS } from "../src/site/base";
import { COLOR, POSITION } from "../src/site/tokens";

const channel = (v: number): number => {
  const c = v / 255;
  return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
};
const rgb = (hex: string): [number, number, number] =>
  [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16)) as [number, number, number];
const luminance = (c: [number, number, number]): number =>
  0.2126 * channel(c[0]) + 0.7152 * channel(c[1]) + 0.0722 * channel(c[2]);
const ratio = (a: [number, number, number], b: [number, number, number]): number => {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number];
  return (hi + 0.05) / (lo + 0.05);
};

describe("the position tag", () => {
  for (const [name, color] of Object.entries(POSITION)) {
    it(`reads at 4.5:1 for ${name}: its color on 20% of it over the page`, () => {
      const fg = rgb(color);
      const bg = rgb(COLOR.bg);
      const tint = fg.map((v, i) => Math.round(v * 0.2 + (bg[i] as number) * 0.8)) as [
        number,
        number,
        number,
      ];
      expect(ratio(fg, tint)).toBeGreaterThanOrEqual(4.5);
    });
  }

  it("has a plain background before color-mix", () => {
    const rule = SITE_CSS.split("\n").find((l) => l.startsWith(".ot-pos {")) ?? "";
    expect(rule.indexOf("background: var(--ot-raised)")).toBeGreaterThan(-1);
    expect(rule.indexOf("background: var(--ot-raised)")).toBeLessThan(rule.indexOf("color-mix"));
  });

  it("knows every position the pages show", () => {
    for (const pos of ["QB", "RB", "WR", "TE", "K"])
      // DEF is the default look
      expect(SITE_CSS).toContain(`.ot-pos[data-pos="${pos}"]`);
  });
});

describe("the filter chip", () => {
  it("shows the chosen chip to everyone: white, and it is a pressed button", () => {
    expect(SITE_CSS).toContain('.ot-chips button[aria-pressed="true"]');
  });
});

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return sources(path);
    return /\.(ts|tsx)$/.test(name) ? [path] : [];
  });
}

describe("page styles", () => {
  const SRC = join(import.meta.dirname, "../src");
  // The draft panel keeps its own variables (it lives in a shadow root); the shared files
  // define the tag.
  const OWN = new Set(["ui", "site", "demo", "extension"]);
  const pages = sources(SRC).filter(
    (f) => !OWN.has(f.slice(SRC.length + 1).split(/[\\/]/)[0] ?? ""),
  );

  it("define no position color of their own", () => {
    const bad = pages.filter((file) =>
      /\.[a-z]+-pos-(QB|RB|WR|TE|K|DEF)\b|\[data-pos=["']?(QB|RB|WR|TE|K|DEF)/.test(
        readFileSync(file, "utf8"),
      ),
    );
    expect(bad).toEqual([]);
  });

  it("define no filter chip look of their own", () => {
    const bad = pages.filter((file) =>
      /\.[a-z]+-chips? ?button|\.[a-z]+-chip\[aria-pressed/.test(readFileSync(file, "utf8")),
    );
    expect(bad).toEqual([]);
  });
});
