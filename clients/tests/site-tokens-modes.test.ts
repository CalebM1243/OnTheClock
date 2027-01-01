/**
 * Both colour sets (dark and light, src/site/tokens.ts): the same names in each, every
 * text colour 4.5:1 on every surface and on its own tint, marks and chart lines 3:1,
 * and the CSS that picks a set (the device, or `data-theme` from the switch).
 */
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import { CHART, COLOR, LIGHT, POSITION, TOKENS_CSS } from "../src/site/tokens";
import { DRAFT_BOARD_CSS } from "../src/ui/draft-board.styles";
import { PANEL_CSS } from "../src/ui/styles";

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

/** `color-mix(in srgb, a share%, b)` of two #rrggbb colours. */
const mix = (a: string, b: string, share: number): string =>
  "#" +
  [1, 3, 5]
    .map((i) => {
      const [x, y] = [parseInt(a.slice(i, i + 2), 16), parseInt(b.slice(i, i + 2), 16)];
      return Math.round(x * share + y * (1 - share))
        .toString(16)
        .padStart(2, "0");
    })
    .join("");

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

    it("the draft board's words are readable on every position's cell", () => {
      const share = /data-pos\] \{ background: color-mix\(in srgb, var\(--pos\) (\d+)%/;
      const word = /otp-cell-line b \{ color: color-mix\(in srgb, var\(--pos\) (\d+)%/;
      const [cellShare, wordShare] = [share, word].map(
        (rule) => Number(rule.exec(DRAFT_BOARD_CSS)?.[1]) / 100,
      ) as [number, number];
      for (const name of ["qb", "rb", "wr", "te", "k", "def"]) {
        const pos = set.position[name] as string;
        const cell = mix(pos, c.surface as string, cellShare);
        for (const text of [c.text, c.text2, mix(pos, c.text as string, wordShare)])
          expect(contrast(text as string, cell), name).toBeGreaterThanOrEqual(4.5);
      }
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

    it("every text colour is readable on the amber card, where its tint is strongest", () => {
      for (const text of ["text", "text2", "muted", "faint", "accentText", "link", "good", "bad"])
        expect(contrast(c[text] as string, c.accentBg as string), text).toBeGreaterThanOrEqual(4.5);
    });

    it("position words are readable on their own tag, and numbers on the hottest heat cell", () => {
      const ground = mode === "dark" ? c.bg : c.surface;
      for (const [name, colour] of Object.entries(set.position)) {
        const tag = mix(colour, ground as string, parseFloat(c.posTint as string) / 100);
        expect(contrast(colour, tag), name).toBeGreaterThanOrEqual(4.5);
      }
      const cell = mode === "dark" ? c.raised : c.inset;
      expect(contrast(c.text as string, mix(set.chart.loss, cell as string, 0.42))).toBeGreaterThan(
        4.5,
      );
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

describe("the light look", () => {
  it("gives light cards an edge and leaves dark ones flat", () => {
    expect([COLOR.cardShadow, COLOR.leadShadow, COLOR.btnShadow]).toEqual(["none", "none", "none"]);
    for (const shadow of [LIGHT.color.cardShadow, LIGHT.color.leadShadow, LIGHT.color.btnShadow])
      expect(shadow).toMatch(/px/);
  });

  // These can't read tokens.ts (a shadow root, a file with no script, the first paint), so
  // each keeps its own copy: a color changed here only would leave them a shade off.
  const copies: Readonly<Record<string, string>> = {
    "extension/options.html": "--ot-",
    "dashboard/guide/index.html": "--ot-",
    "dashboard/privacy/index.html": "--ot-",
    "dashboard/terms/index.html": "--ot-",
  };
  const kebab = (name: string): string => name.replace(/[A-Z0-9]/g, (c) => `-${c.toLowerCase()}`);
  for (const [file, prefix] of Object.entries(copies))
    it(`${file} uses the same light colors`, () => {
      const html = readFileSync(join(__dirname, "..", "src", file), "utf8");
      const block = /prefers-color-scheme: light\) \{([\s\S]*?)\}\s*\}/.exec(html)?.[1] ?? "";
      const own = new Map(
        [...block.matchAll(/(--[\w-]+): (#[0-9a-f]{6})/g)].map((m) => [m[1], m[2]]),
      );
      expect(own.size).toBeGreaterThan(5);
      for (const [name, value] of Object.entries(LIGHT.color)) {
        const mine = own.get(prefix + kebab(name));
        if (mine !== undefined) expect(mine, name).toBe(value);
      }
    });

  it("the guide's cards have the site's light shadow, and none in dark", () => {
    const html = readFileSync(join(__dirname, "..", "src", "dashboard/guide/index.html"), "utf8");
    const shadows = [...html.matchAll(/--ot-card-shadow:\s*([^;]+);/g)].map((m) =>
      m[1]?.replace(/\s+/g, " ").replaceAll("0.", "."),
    );
    expect(shadows).toEqual(["none", LIGHT.color.cardShadow, LIGHT.color.cardShadow]);
  });

  it("the draft panel's light set is the site's, and both of its copies agree", () => {
    const blocks = [...PANEL_CSS.matchAll(/color-scheme: light; ([^}]*)\}/g)].map((m) =>
      m[1]?.trim(),
    );
    expect(blocks.length).toBe(2);
    expect(blocks[0]).toBe(blocks[1]);
    const own = (name: string): string | undefined =>
      new RegExp(`--${name}: (#[0-9a-f]{6})`).exec(blocks[0] ?? "")?.[1];
    const c = LIGHT.color;
    expect({
      bg: own("bg"),
      raised: own("raised"),
      row: own("row"),
      line: own("line"),
      field: own("field"),
      text: own("text"),
      soft: own("soft"),
      muted: own("muted"),
      faint: own("faint"),
      mark: own("accent-mark"),
      words: own("accent-text"),
      tint: own("accent-bg"),
      good: own("good"),
      bad: own("bad"),
      link: own("link"),
    }).toEqual({
      bg: c.bg,
      raised: c.surface,
      row: c.inset,
      line: c.line,
      field: c.field,
      text: c.text,
      soft: c.text2,
      muted: c.muted,
      faint: c.faint,
      mark: c.accentMark,
      words: c.accentText,
      tint: c.accentBg,
      good: c.good,
      bad: c.bad,
      link: c.link,
    });
  });
});

describe("names and words", () => {
  it("are never written in accentMark: in light it is under 4.5:1 on a card", () => {
    expect(contrast(LIGHT.color.accentMark, LIGHT.color.surface)).toBeLessThan(4.5);
    const src = join(__dirname, "../src");
    const sheets = readdirSync(src, { recursive: true, encoding: "utf8" }).filter((f) =>
      f.endsWith("styles.ts"),
    );
    expect(sheets.length).toBeGreaterThan(20);
    const wrong = sheets.flatMap((f) =>
      [...readFileSync(join(src, f), "utf8").matchAll(/([^{}`\n]*)\{([^{}]*)\}/g)]
        .filter(
          ([, selector, body]) =>
            /-(name|words)\b/.test(selector as string) &&
            /(^|;)\s*color: var\(--ot-accent-mark\)/.test(body as string),
        )
        .map(([, selector]) => `${f}: ${selector}`),
    );
    expect(wrong).toEqual([]);
  });
});
