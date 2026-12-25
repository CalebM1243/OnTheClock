/**
 * The design tokens every dashboard page shares: colours, type sizes, spacing, radii
 * and control heights, as CSS custom properties on `:root`. Pages use `var(--ot-...)`
 * instead of hex values, so one change here restyles every page the same way.
 *
 * The draft panel (ui/styles.ts) keeps its own variables on `.otc`, because in the
 * extension it lives in a shadow root that `:root` can't reach. It uses the same
 * values for the same roles.
 *
 * Contrast (WCAG AA): every text colour here, `--ot-faint` included, is at least
 * 4.5:1 on `--ot-bg`, `--ot-surface`, `--ot-raised` and `--ot-inset`
 * (tests/site-tokens.test.ts checks it), and `--ot-accent-ink` on amber is 10:1.
 */

/** Colours by role. Text colours, then surfaces, then the accent, then states. */
export const COLOR = {
  /** The page. */
  bg: "#1a1210",
  /** A card on the page. */
  surface: "#261b17",
  /** Something raised inside a card (a tile, a row on hover, a selected chip). */
  raised: "#33251f",
  /** Something sunk into a card (an input, a chart's plot area, a list row). */
  inset: "#201613",
  line: "#443229",
  lineStrong: "#5e473a",
  /** The border of anything you type or choose in: 3:1 on the page (WCAG 1.4.11). */
  field: "#8a7362",
  text: "#f8f1e6",
  text2: "#e4d8c8",
  muted: "#c0ae9b",
  faint: "#b09d8a",
  /** The brand amber: your turn, the main button, the one thing to look at. */
  accent: "#ffb224",
  /** The logo's two posts: the starter (amber) and the backup (cream). A light page
   * swaps in darker values, since cream would vanish on white. */
  markStarter: "#ffb224",
  markBackup: "#f6f1e6",
  /** Text on an amber fill. */
  accentInk: "#1f1204",
  /** The amber fill when the pointer is over it. */
  accentHover: "#ffc14d",
  /** Amber as a line, border, bar or dot (a mark, never words): 3:1 on the surface. */
  accentMark: "#ffb224",
  /** Amber text on a dark surface where full amber shouts (labels, kickers). */
  accentText: "#ffd27a",
  accentBg: "#3a2710",
  accentLine: "#6e4f14",
  link: "#9cc4ff",
  focus: "#9cc4ff",
  /** Gains, good news. Text colour; charts use CHART.gain. */
  good: "#7fe0a8",
  goodBg: "#16291c",
  goodLine: "#2d5f42",
  /** Losses, injuries, errors. Text colour; charts use CHART.loss. */
  bad: "#ff9484",
  badBg: "#3b1a15",
  badLine: "#7a382d",
  /** Text on a red fill (the delete button). */
  badInk: "#1f1204",
  warn: "#ffcb52",
  /** How much of its colour a position tag mixes into its own background. */
  posTint: "20%",
} as const;

/**
 * Chart colours, checked with the dataviz palette validator on `--ot-surface`
 * (dark mode): every pair clears 3:1 contrast and the colour-blind separation target.
 * `series` is in a fixed order: a chart with two series uses the first two, always in
 * this order (amber is "the advice" or "you", blue "the real managers" or "the rest").
 * `gain`/`loss` sit either side of a zero line and always carry a signed number too,
 * so they are never told apart by colour alone (red-green colour blindness).
 */
export const CHART = {
  series: ["#ffb224", "#4d8ff0"] as const,
  gain: "#2fb487",
  loss: "#ee6a5c",
  /** Lines and points for "everyone else" when one series is picked out. */
  other: "#8a7362",
  grid: "#443229",
  axis: "#8a7362",
  label: "#e4d8c8",
} as const;

/**
 * Identity colours for the five positions (and a few extra hues for tiers), bright
 * enough to carry dark text on top (`--ot-bg` ink, at least 7:1) or to sit as a
 * coloured mark on `--ot-surface` (at least 3:1). They name a thing, never a good or
 * bad: gain/loss use CHART.gain/loss.
 */
export const POSITION = {
  qb: "#ff7b9a",
  rb: "#3ddc97",
  wr: "#5cb8ff",
  te: "#ffb224",
  k: "#c89bff",
  def: "#b5c0cc",
  teal: "#7fe3e0",
  orange: "#ff9f6b",
} as const;

/** Font sizes, in px. Body is 15; nothing is smaller than 12. */
export const TYPE = {
  xs: 12,
  sm: 13,
  base: 15,
  md: 17,
  lg: 20,
  xl: 24,
  title: 32,
  display: 40,
  hero: 72,
} as const;

/** The spacing scale, in px: everything is a multiple of 4. */
export const SPACE = [0, 4, 8, 12, 16, 20, 24, 32, 48] as const;

/** Corner radii, in px. */
export const RADIUS = { sm: 6, md: 10, lg: 14, pill: 999 } as const;

/** The height of a button, input or tab: 44 px, a finger's width (WCAG 2.5.5). */
export const CONTROL = 44;

const kebab = (name: string): string => name.replace(/[A-Z0-9]/g, (c) => `-${c.toLowerCase()}`);

/** The light set: the same names as the dark ones above, with values for a light page. */
export const LIGHT = {
  color: {
    bg: "#f4f1ea",
    surface: "#ffffff",
    raised: "#efe9dd",
    inset: "#faf7f1",
    line: "#dcd4c6",
    lineStrong: "#b9ad9b",
    field: "#8c7e6d",
    text: "#1c1713",
    text2: "#3a322b",
    muted: "#5f5449",
    faint: "#675c50",
    accent: "#ffb224",
    accentInk: "#1f1204",
    accentHover: "#f2a100",
    accentMark: "#a86500",
    accentText: "#7a4d00",
    accentBg: "#fff0cf",
    accentLine: "#e0b65c",
    link: "#1a55a8",
    focus: "#1a55a8",
    good: "#0e6b43",
    goodBg: "#e2f3e8",
    goodLine: "#9ccfb1",
    bad: "#b3261e",
    badBg: "#fde9e6",
    badLine: "#e8b0a8",
    badInk: "#ffffff",
    markStarter: "#d98a00",
    markBackup: "#1c1713",
    warn: "#7a4d00",
    posTint: "10%",
  },
  chart: {
    series: ["#b06a00", "#2f6fd0"] as const,
    gain: "#12875a",
    loss: "#c93a2d",
    other: "#8c7e6d",
    grid: "#dcd4c6",
    axis: "#8c7e6d",
    label: "#3a322b",
  },
  position: {
    qb: "#a3123f",
    rb: "#0b6b40",
    wr: "#0a5a94",
    te: "#8a4b00",
    k: "#6a35ad",
    def: "#4a5560",
    teal: "#0b6663",
    orange: "#a3401a",
  },
} as const;

type ColorSet = {
  color: Record<string, string>;
  chart: {
    series: readonly string[];
    gain: string;
    loss: string;
    other: string;
    grid: string;
    axis: string;
    label: string;
  };
  position: Record<string, string>;
};

/** One set of colours as custom-property declarations (the same names for both modes). */
const colorVars = (set: ColorSet): string =>
  [
    ...Object.entries(set.color).map(([name, value]) => `--ot-${kebab(name)}: ${value};`),
    ...set.chart.series.map((value, i) => `--ot-series-${i + 1}: ${value};`),
    `--ot-gain: ${set.chart.gain}; --ot-loss: ${set.chart.loss}; --ot-other: ${set.chart.other};`,
    `--ot-grid: ${set.chart.grid}; --ot-axis: ${set.chart.axis}; --ot-chart-label: ${set.chart.label};`,
    ...Object.entries(set.position).map(([name, value]) => `--ot-pos-${name}: ${value};`),
  ].join(" ");

const DARK_VARS = colorVars({ color: COLOR, chart: CHART, position: POSITION });
const LIGHT_VARS = colorVars(LIGHT);

/**
 * The tokens as CSS custom properties, for the top of every page's stylesheet.
 * Dark is the default. The light set applies when the device is light, unless the page
 * says `data-theme="dark"`, and always with `data-theme="light"` (the switch, #1168).
 */
export const TOKENS_CSS = `
:root {
  color-scheme: dark;
  ${DARK_VARS}
  ${Object.entries(TYPE)
    .map(([name, px]) => `--ot-text-${name}: ${px}px;`)
    .join(" ")}
  ${SPACE.map((px, i) => `--ot-space-${i}: ${px}px;`).join(" ")}
  --ot-radius-sm: ${RADIUS.sm}px; --ot-radius-md: ${RADIUS.md}px; --ot-radius-lg: ${RADIUS.lg}px; --ot-radius-pill: ${RADIUS.pill}px;
  --ot-control: ${CONTROL}px;
  --ot-fast: 120ms; --ot-slow: 200ms;
  --ot-font: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  --ot-font-head: "Barlow Condensed", "Barlow Condensed Fallback", "Arial Narrow", sans-serif;
}
@media (prefers-color-scheme: light) {
  :root:not([data-theme="dark"]) { color-scheme: light; ${LIGHT_VARS} }
}
:root[data-theme="light"] { color-scheme: light; ${LIGHT_VARS} }
/* "Increase contrast" (a phone in bright light, or Windows): the grey notes and the
   hairlines take the brighter shades. */
@media (prefers-contrast: more) {
  :root:root:root { --ot-muted: var(--ot-text-2); --ot-faint: var(--ot-text-2); --ot-line: var(--ot-axis); --ot-line-strong: var(--ot-axis); }
}
`;

/** The page-wide basics every page starts from: the page's colours and type, links, focus
 * rings, headings and the screen-reader-only class. Separate from the shared look (base.ts)
 * so a page that has a look of its own, like the front page, doesn't download that. */
export const RESET_CSS = `
html, body { margin: 0; min-height: 100%; background: var(--ot-bg); color: var(--ot-text); font: 400 var(--ot-text-base)/1.5 var(--ot-font); -webkit-font-smoothing: antialiased; }
:where(a) { color: var(--ot-link); text-underline-offset: 2px; }
:where(a, button, input, select, textarea, summary, [tabindex]):focus-visible { outline: 2px solid var(--ot-focus); outline-offset: 2px; }
:where(h1, h2, h3, h4) { line-height: 1.25; text-wrap: balance; }
:where(input[type="checkbox"], input[type="radio"]) { accent-color: var(--ot-accent-mark); width: 18px; height: 18px; }
.ot-sr { position: absolute; width: 1px; height: 1px; margin: -1px; padding: 0; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; border: 0; }
.num { font-variant-numeric: tabular-nums; }
`;
