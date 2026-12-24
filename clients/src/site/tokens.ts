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
  bg: "#0f1318",
  /** A card on the page. */
  surface: "#171c23",
  /** Something raised inside a card (a tile, a row on hover, a selected chip). */
  raised: "#1d242d",
  /** Something sunk into a card (an input, a chart's plot area, a list row). */
  inset: "#12171d",
  line: "#2a323d",
  lineStrong: "#3a4553",
  text: "#eef1f5",
  text2: "#cfd6df",
  muted: "#a7b1bf",
  faint: "#8e99a8",
  /** The brand amber: your turn, the main button, the one thing to look at. */
  accent: "#ffb224",
  /** The logo's two posts: the starter (amber) and the backup (cream). A light page
   * swaps in darker values, since cream would vanish on white. */
  markStarter: "#ffb224",
  markBackup: "#f6f1e6",
  /** Text on an amber fill. */
  accentInk: "#1a1304",
  /** Amber text on a dark surface where full amber shouts (labels, kickers). */
  accentText: "#ffd27a",
  accentBg: "#2a2110",
  accentLine: "#5c4512",
  link: "#8ab8ff",
  focus: "#8ab8ff",
  /** Gains, good news. Text colour; charts use CHART.gain. */
  good: "#5fe3b5",
  goodBg: "#10261d",
  goodLine: "#1f5c44",
  /** Losses, injuries, errors. Text colour; charts use CHART.loss. */
  bad: "#ff8a7a",
  badBg: "#2c1613",
  badLine: "#6b2f26",
  warn: "#ffcb52",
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
  other: "#5b6676",
  grid: "#2a323d",
  axis: "#5a6676",
  label: "#cfd6df",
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
  te: "#ff9f6b",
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
  display: 40,
} as const;

/** The spacing scale, in px: everything is a multiple of 4. */
export const SPACE = [0, 4, 8, 12, 16, 20, 24, 32, 48] as const;

/** Corner radii, in px. */
export const RADIUS = { sm: 6, md: 10, lg: 14, pill: 999 } as const;

/** The height of a button, input or tab: 44 px, a finger's width (WCAG 2.5.5). */
export const CONTROL = 44;

const kebab = (name: string): string => name.replace(/[A-Z0-9]/g, (c) => `-${c.toLowerCase()}`);

/** The tokens as CSS custom properties, for the top of every page's stylesheet. */
export const TOKENS_CSS = `
:root {
  color-scheme: dark;
  ${Object.entries(COLOR)
    .map(([name, value]) => `--ot-${kebab(name)}: ${value};`)
    .join(" ")}
  ${CHART.series.map((value, i) => `--ot-series-${i + 1}: ${value};`).join(" ")}
  --ot-gain: ${CHART.gain}; --ot-loss: ${CHART.loss}; --ot-other: ${CHART.other};
  --ot-grid: ${CHART.grid}; --ot-axis: ${CHART.axis}; --ot-chart-label: ${CHART.label};
  ${Object.entries(POSITION)
    .map(([name, value]) => `--ot-pos-${name}: ${value};`)
    .join(" ")}
  ${Object.entries(TYPE)
    .map(([name, px]) => `--ot-text-${name}: ${px}px;`)
    .join(" ")}
  ${SPACE.map((px, i) => `--ot-space-${i}: ${px}px;`).join(" ")}
  --ot-radius-sm: ${RADIUS.sm}px; --ot-radius-md: ${RADIUS.md}px; --ot-radius-lg: ${RADIUS.lg}px; --ot-radius-pill: ${RADIUS.pill}px;
  --ot-control: ${CONTROL}px;
  --ot-font: Inter, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
}
/* "Increase contrast" (a phone in bright light, or Windows): the grey notes and the
   hairlines take the brighter shades. */
@media (prefers-contrast: more) {
  :root { --ot-muted: var(--ot-text-2); --ot-faint: var(--ot-text-2); --ot-line: var(--ot-axis); --ot-line-strong: var(--ot-axis); }
}
`;
