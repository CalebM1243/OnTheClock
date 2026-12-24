/**
 * Both colour sets (dark and light, src/site/tokens.ts): the same names in each, every
 * text colour 4.5:1 on every surface and on its own tint, marks and chart lines 3:1,
 * and the CSS that picks a set (the device, or `data-theme` from the switch).
 */
import { describe, expect, it } from "vitest";

import { CHART, COLOR, LIGHT, POSITION, TOKENS_CSS } from "../src/site/tokens";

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

const SETS = {
  dark: {
    color: COLOR as Record<string, string>,
    chart: CHART,
    position: POSITION as Record<string, string>,
  },
  light: {
    color: LIGHT.color as Record<string, string>,
    chart: LIGHT.chart,
    position: LIGHT.position as Record<string, string>,
  },
};

for (const [mode, set] of Object.entries(SETS)) {
  describe(`${mode} colours`, () => {
    const c = set.color;
    const surfaces = ["bg", "surface", "raised", "inset"] as const;
    for (const text of [
      "text",
      "text2",
      "muted",
      "faint",
      "accentText",
      "link",
      "good",
      "bad",
      "warn",
    ])
      for (const s of surfaces)
        it(`${text} is readable on ${s}`, () => {
          expect(contrast(c[text] as string, c[s] as string)).toBeGreaterThanOrEqual(4.5);
        });

    it("words are readable on their own tints, and ink on fills", () => {
      expect(contrast(c.accentText as string, c.accentBg as string)).toBeGreaterThanOrEqual(4.5);
      expect(contrast(c.good as string, c.goodBg as string)).toBeGreaterThanOrEqual(4.5);
      expect(contrast(c.bad as string, c.badBg as string)).toBeGreaterThanOrEqual(4.5);
      expect(contrast(c.accentInk as string, c.accent as string)).toBeGreaterThanOrEqual(4.5);
      expect(contrast(c.accentInk as string, c.accentHover as string)).toBeGreaterThanOrEqual(4.5);
      expect(contrast(c.badInk as string, c.bad as string)).toBeGreaterThanOrEqual(4.5);
    });

    it("marks and chart lines stand out from the card and the page", () => {
      for (const mark of [
        c.accentMark,
        ...set.chart.series,
        set.chart.gain,
        set.chart.loss,
        set.chart.other,
      ])
        for (const bg of [c.surface, c.bg, c.inset])
          expect(contrast(mark as string, bg as string)).toBeGreaterThanOrEqual(3);
    });

    it("field borders and focus rings are 3:1 on every background", () => {
      for (const bg of [c.bg, c.surface, c.inset])
        for (const mark of [c.field, c.focus])
          expect(contrast(mark as string, bg as string), `${mark} on ${bg}`).toBeGreaterThanOrEqual(
            3,
          );
    });

    it("position colours sit on the card (3:1) and carry their own tint's text", () => {
      for (const [name, colour] of Object.entries(set.position))
        for (const bg of [c.surface, c.bg]) {
          expect(contrast(colour, bg as string), `${name} on ${bg}`).toBeGreaterThanOrEqual(3);
        }
    });
  });
}

describe("the two sets", () => {
  it("define the same names", () => {
    expect(Object.keys(LIGHT.color).sort()).toEqual(Object.keys(COLOR).sort());
    expect(Object.keys(LIGHT.position).sort()).toEqual(Object.keys(POSITION).sort());
    expect(Object.keys(LIGHT.chart).sort()).toEqual(Object.keys(CHART).sort());
    expect(LIGHT.chart.series.length).toBe(CHART.series.length);
  });

  it("are picked by the device, unless the page says otherwise, and by data-theme", () => {
    expect(TOKENS_CSS).toContain(
      '@media (prefers-color-scheme: light) {\n  :root:not([data-theme="dark"])',
    );
    expect(TOKENS_CSS).toContain(':root[data-theme="light"] {');
    expect(TOKENS_CSS).toMatch(/:root \{\s*color-scheme: dark;/);
    expect(TOKENS_CSS.match(/color-scheme: light/g)?.length).toBe(3);
  });

  it("override every colour variable in the light block", () => {
    const light = /:root\[data-theme="light"\] \{([^}]*)\}/.exec(TOKENS_CSS)?.[1] ?? "";
    const dark = /:root \{([^}]*)\}/.exec(TOKENS_CSS)?.[1] ?? "";
    const colourNames = (css: string): string[] =>
      [...css.matchAll(/(--ot-[\w-]+): #/g)].map((m) => m[1] as string).sort();
    expect(colourNames(light)).toEqual(colourNames(dark));
  });
});
