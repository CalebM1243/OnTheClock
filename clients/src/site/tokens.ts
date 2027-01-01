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
  /** What that color is mixed into: white on a light page, or blue turns grey on cream. */
  posGround: "var(--ot-bg)",
  /** The empty end of a heat map: a cell with no color in it yet. */
  heatGround: "var(--ot-raised)",
  /** A plain button: its fill, under the pointer, the small shadow that lifts it, and its
   * edge where a dark one has none (Draft in the practice list). */
  btn: "var(--ot-raised)",
  btnHover: "color-mix(in srgb, var(--ot-raised) 88%, var(--ot-text))",
  btnShadow: "none",
  btnEdge: "transparent",
  /** A figure's own small box inside a card (this week's points on a player's view), and
   * its edge: a light one is cream with a hairline, not a slab of tan. */
  tile: "var(--ot-raised)",
  tileEdge: "transparent",
  /** The edge of a filled amber button. */
  accentEdge: "#ffb224",
  /** The amber fill of a bar that says a number: 3:1 on every surface, so its end shows. */
  meter: "#ffb224",
  /** Parts it from a green part beside it, where the two are alike to some eyes. */
  meterGap: "#00000000",
  /** How strong a team's color is behind its player, against the dark page's strength. White
   * turns a full wash to candy pink or to mud. */
  teamWash: "100%",
  /** The shapes that stand in for what is still loading: quiet, on white too. */
  waiting: "#33251f",
  /** A light page takes the outline off a white or pale picture: an edge round a club's
   * logo, and a hairline round a picture a manager chose. */
  logoEdge: "none",
  pictureEdge: "transparent",
  /** The top of the card with this week's score: lighter than the page, never tan on white. */
  leadTop: "var(--ot-raised)",
  /** What sets a card off from the page. Dark cards are lighter than the page and need
   * nothing; a light card is a sheet of paper, so it gets a hairline and a soft brown
   * shadow. `leadShadow` is the same for the one amber-tinted card on a page. */
  cardShadow: "none",
  leadShadow: "none",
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

/** Font sizes, in px at the default text size: each is that many `--ot-u`, so it grows with
 * the text size a person asks their phone or browser for. Body is 15; nothing is smaller
 * than 12. */
export const TYPE = {
  xs: 12,
  sm: 13,
  base: 15,
  md: 17,
  lg: 20,
  xl: 24,
  title: 32,
  display: 40,
  /** The one big figure of a named moment (a score, a countdown), and its laptop size. */
  big: 56,
  hero: 72,
  giant: 96,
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
    bg: "#f5efe3",
    surface: "#fffdf9",
    raised: "#eedfc7",
    inset: "#fbf5ea",
    line: "#e8dac5",
    lineStrong: "#c9b291",
    field: "#8f7457",
    text: "#2a1911",
    text2: "#443228",
    muted: "#66513f",
    faint: "#6d5746",
    accent: "#ffb224",
    accentInk: "#1f1204",
    accentHover: "#f7a50f",
    accentMark: "#ba6c00",
    accentText: "#784600",
    accentBg: "#ffe7b8",
    accentLine: "#e5b45a",
    link: "#1a55a8",
    focus: "#1a55a8",
    good: "#0d6540",
    goodBg: "#e0f1e2",
    goodLine: "#9fceaf",
    bad: "#ad231b",
    badBg: "#fde7e0",
    badLine: "#e9b1a4",
    badInk: "#ffffff",
    markStarter: "#d98a00",
    markBackup: "#2a1911",
    warn: "#784600",
    posTint: "12%",
    posGround: "var(--ot-surface)",
    heatGround: "var(--ot-inset)",
    btn: "var(--ot-surface)",
    btnHover: "var(--ot-inset)",
    btnShadow: "0 1px 2px rgb(94 58 22 / .14)",
    btnEdge: "var(--ot-line-strong)",
    tile: "var(--ot-inset)",
    tileEdge: "var(--ot-line)",
    accentEdge: "#e2950c",
    meter: "#ba6c00",
    meterGap: "#fffdf9",
    teamWash: "55%",
    waiting: "#f4ead9",
    logoEdge: "drop-shadow(0 0 1px rgb(42 25 17 / .65))",
    pictureEdge: "rgb(94 58 22 / .3)",
    leadTop: "var(--ot-inset)",
    cardShadow:
      "0 0 0 1px rgb(94 58 22 / .08), 0 1px 2px rgb(94 58 22 / .08), 0 10px 24px -12px rgb(94 58 22 / .22)",
    leadShadow:
      "0 0 0 1px rgb(186 108 0 / .26), 0 1px 2px rgb(94 58 22 / .08), 0 12px 28px -12px rgb(186 108 0 / .32)",
  },
  chart: {
    series: ["#ba6c00", "#2f6fd0"] as const,
    gain: "#12835a",
    loss: "#c93a2d",
    other: "#8c7d6e",
    grid: "#e8dac5",
    axis: "#8f7457",
    label: "#443228",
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
export const LIGHT_VARS = colorVars(LIGHT);

/**
 * The tokens as CSS custom properties, for the top of every page's stylesheet.
 * Dark is the default. The light set applies when the device is light, unless the page
 * says `data-theme="dark"`, and always with `data-theme="light"` (the switch, #1168).
 */
export const TOKENS_CSS = `
:root {
  color-scheme: dark;
  /* 1 px at the default text size, up to 2 px at 200%. */
  --ot-u: clamp(1px, calc(1rem / 16), 2px);
  /* 0px up to 140% text, then more than any width: turns a rule off or on for large text. */
  --ot-large: clamp(0px, calc((var(--ot-u) - 1.4px) * 9999), 999px);
  ${DARK_VARS}
  ${Object.entries(TYPE)
    .map(([name, px]) => `--ot-text-${name}: calc(${px} * var(--ot-u));`)
    .join(" ")}
  ${SPACE.map((px, i) => `--ot-space-${i}: ${px}px;`).join(" ")}
  --ot-radius-sm: ${RADIUS.sm}px; --ot-radius-md: ${RADIUS.md}px; --ot-radius-lg: ${RADIUS.lg}px; --ot-radius-pill: ${RADIUS.pill}px;
  --ot-control: ${CONTROL}px;
  --ot-fast: 120ms; --ot-slow: 200ms;
  --ot-font: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  --ot-font-head: "Barlow Condensed", "Barlow Condensed Fallback", "Arial Narrow", sans-serif;
}
/* An iPhone gives its text size setting only through its own text style, 17 px by default. */
@supports (font: -apple-system-body) and (-webkit-touch-callout: default) {
  :root { font: -apple-system-body; --ot-u: clamp(1px, calc(1rem / 17), 2px); }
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

/* The focus ring is for keys: site/touch.ts says when the last thing done was a tap. A box
 * that is typed in keeps its ring. */
export const TOUCHED_CSS = `:root[data-touched] :not(input, select, textarea):focus-visible, :root[data-touched] :focus-visible::after { outline: none !important; }`;

/** The page-wide basics every page starts from: the page's colours and type, links, focus
 * rings, headings and the screen-reader-only class. Separate from the shared look (base.ts)
 * so a page that has a look of its own, like the front page, doesn't download that. */
export const RESET_CSS = `
html, body { margin: 0; min-height: 100%; background: var(--ot-bg); color: var(--ot-text); -webkit-font-smoothing: antialiased; }
body { font: 400 var(--ot-text-base)/1.5 var(--ot-font); }
:where(a) { color: var(--ot-link); text-underline-offset: 2px; }
img[src*="teamlogos"] { filter: var(--ot-logo-edge); }
:where(a, button, input, select, textarea, summary, [tabindex]):focus-visible { outline: 2px solid var(--ot-focus); outline-offset: 2px; }
${TOUCHED_CSS}
:where(h1, h2, h3, h4) { line-height: 1.25; text-wrap: balance; }
:where(input[type="checkbox"], input[type="radio"], input[type="range"]) { accent-color: var(--ot-accent-mark); }
:where(input[type="checkbox"], input[type="radio"]) { width: 18px; height: 18px; }
.ot-sr { position: absolute; width: 1px; height: 1px; margin: -1px; padding: 0; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; border: 0; }
.num { font-variant-numeric: tabular-nums; }
`;
