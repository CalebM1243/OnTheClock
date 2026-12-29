/**
 * The shared design tokens (src/site/tokens.ts): every text colour must stay readable
 * (WCAG AA, 4.5:1) on every surface it is used on, the chart colours must stand out
 * from the card (3:1, WCAG 1.4.11), and the CSS must define every token a page uses.
 */
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import { SITE_CSS } from "../src/site/base";
import { CHART, COLOR, LIGHT, TOKENS_CSS } from "../src/site/tokens";

/** WCAG relative luminance of a #rrggbb colour. */
function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const v = parseInt(hex.slice(i, i + 2), 16) / 255;
    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  }) as [number, number, number];
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
const contrast = (a: string, b: string): number => {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number];
  return (hi + 0.05) / (lo + 0.05);
};

const SURFACES = { bg: COLOR.bg, surface: COLOR.surface, raised: COLOR.raised, inset: COLOR.inset };
const TEXTS = {
  text: COLOR.text,
  text2: COLOR.text2,
  muted: COLOR.muted,
  faint: COLOR.faint,
  accent: COLOR.accent,
  accentText: COLOR.accentText,
  link: COLOR.link,
  good: COLOR.good,
  bad: COLOR.bad,
  warn: COLOR.warn,
};

describe("design tokens", () => {
  for (const [text, fg] of Object.entries(TEXTS))
    for (const [surface, bg] of Object.entries(SURFACES))
      it(`${text} text is readable on ${surface}`, () => {
        expect(contrast(fg, bg)).toBeGreaterThanOrEqual(4.5);
      });

  it("amber text on the amber tint, and dark ink on amber, are readable", () => {
    expect(contrast(COLOR.accentText, COLOR.accentBg)).toBeGreaterThanOrEqual(4.5);
    expect(contrast(COLOR.accentInk, COLOR.accent)).toBeGreaterThanOrEqual(4.5);
    expect(contrast(COLOR.bg, COLOR.text)).toBeGreaterThanOrEqual(4.5);
    expect(contrast(COLOR.good, COLOR.goodBg)).toBeGreaterThanOrEqual(4.5);
    expect(contrast(COLOR.bad, COLOR.badBg)).toBeGreaterThanOrEqual(4.5);
  });

  it.each([
    ["dark", COLOR],
    ["light", LIGHT.color],
  ])("the end of a bar shows in %s mode", (_, color) => {
    for (const bg of [color.surface, color.raised, color.inset])
      expect(contrast(color.meter, bg)).toBeGreaterThanOrEqual(3);
  });

  it("chart marks stand out from the card and the page", () => {
    for (const mark of [...CHART.series, CHART.gain, CHART.loss])
      for (const bg of [COLOR.surface, COLOR.bg, COLOR.inset])
        expect(contrast(mark, bg)).toBeGreaterThanOrEqual(3);
  });

  it("defines every --ot- variable the site's styles use", () => {
    const defined = new Set([...TOKENS_CSS.matchAll(/(--ot-[\w-]+):/g)].map((m) => m[1]));
    const used = new Set([...SITE_CSS.matchAll(/var\((--ot-[\w-]+)/g)].map((m) => m[1]));
    expect([...used].filter((name) => !defined.has(name))).toEqual([]);
  });

  it("every page's styles use only defined --ot- variables", () => {
    const defined = new Set([...TOKENS_CSS.matchAll(/(--ot-[\w-]+):/g)].map((m) => m[1]));
    const files: string[] = [];
    const walk = (dir: string): void => {
      for (const name of readdirSync(dir)) {
        const path = join(dir, name);
        if (statSync(path).isDirectory()) walk(path);
        else if (/\.(ts|tsx)$/.test(name)) files.push(path);
      }
    };
    walk(join(__dirname, "..", "src"));
    const missing = files.flatMap((file) =>
      [...readFileSync(file, "utf8").matchAll(/var\((--ot-[\w-]+)/g)]
        .map((m) => m[1] as string)
        .filter((name) => !defined.has(name))
        .map((name) => `${file}: ${name}`),
    );
    expect(missing).toEqual([]);
  });

  it("styles search placeholders with a valid rule, at least 4.5:1 on every field background", () => {
    // A pseudo-element can't sit inside :where(), which drops the whole rule: the
    // browser's own #757575 then shows (3.7:1 on the card).
    const rule = /([^{}]*)::placeholder \{([^}]*)\}/.exec(SITE_CSS);
    expect(rule).not.toBeNull();
    expect(rule?.[1]).not.toMatch(/:where\([^)]*$/);
    expect(rule?.[2]).toMatch(/opacity: 1/);
    const token = /color: var\(--ot-([a-z0-9-]+)\)/.exec(rule?.[2] ?? "")?.[1];
    const colour = COLOR[token as keyof typeof COLOR];
    for (const surface of [COLOR.surface, COLOR.inset, COLOR.raised])
      expect(contrast(colour, surface)).toBeGreaterThanOrEqual(4.5);
  });

  it("sizes text from one unit that follows the text size setting (#1018)", () => {
    for (const name of ["xs", "sm", "base", "md", "lg", "xl", "title", "display", "hero"])
      expect(TOKENS_CSS).toMatch(
        new RegExp(`--ot-text-${name}: calc\\(\\d+ \\* var\\(--ot-u\\)\\);`),
      );
    // Never smaller than today, never more than twice.
    expect(TOKENS_CSS).toContain("--ot-u: clamp(1px, calc(1rem / 16), 2px);");
    const apple = /@supports \(font: -apple-system-body\)[^{]*\{([\s\S]*?)\n\}/.exec(TOKENS_CSS);
    expect(apple?.[1]).toContain("font: -apple-system-body;");
    expect(apple?.[1]).toContain("--ot-u: clamp(1px, calc(1rem / 17), 2px);");
    // The root's own size is the browser's: a size of ours there would undo the setting.
    expect(SITE_CSS).not.toMatch(/html[^{}]*\{[^}]*\bfont(-size)?:/);
  });

  it("raises the greys when the person asks for more contrast", () => {
    expect(TOKENS_CSS).toMatch(
      /@media \(prefers-contrast: more\) \{\s*:root:root:root \{[^}]*--ot-muted: var\(--ot-text-2\)[^}]*--ot-faint: var\(--ot-text-2\)/,
    );
  });
});
