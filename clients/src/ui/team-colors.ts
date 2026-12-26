/**
 * One color per NFL team, for the wash behind a player and the ring of a team badge.
 * Decoration only: the team's letters always stand beside it, so nothing is said by color
 * alone. Where a team's first color is close to black (it would vanish on the dark page),
 * its second one stands in. From nflverse's public `teams_colors_logos.csv`.
 */
const FILL: Readonly<Record<string, string>> = {
  ARI: "#97233f",
  ATL: "#a71930",
  BAL: "#4b3ba3",
  BUF: "#00338d",
  CAR: "#0085ca",
  CHI: "#e64100",
  CIN: "#fb4f14",
  CLE: "#ff3c00",
  DAL: "#2b5597",
  DEN: "#fb4f14",
  DET: "#0076b6",
  GB: "#2f6b4f",
  HOU: "#a71930",
  IND: "#1b5fae",
  JAX: "#006778",
  KC: "#e31837",
  LAC: "#007bc7",
  LAR: "#1a4fc4",
  LV: "#a5acaf",
  MIA: "#008e97",
  MIN: "#6a3db0",
  NE: "#c60c30",
  NO: "#d3bc8d",
  NYG: "#2a4bb5",
  NYJ: "#1b7a55",
  PHI: "#00717d",
  PIT: "#ffb612",
  SEA: "#69be28",
  SF: "#aa0000",
  TB: "#a71930",
  TEN: "#4495d2",
  WAS: "#8f2020",
};

/** Letters other sources use for the same team. */
const ALIAS: Readonly<Record<string, string>> = {
  JAC: "JAX",
  LA: "LAR",
  OAK: "LV",
  SD: "LAC",
  STL: "LAR",
  WSH: "WAS",
};

/** Teams whose color is light enough that dark letters read better on it. */
const DARK_INK = new Set([
  "LV",
  "NO",
  "PIT",
  "SEA",
  "CIN",
  "CLE",
  "DEN",
  "TEN",
  "CAR",
  "CHI",
  "MIA",
]);

export interface TeamColor {
  readonly fill: string;
  /** The text color to use on `fill` (4.5:1 or better). */
  readonly ink: string;
}

const NONE: TeamColor = { fill: "#6b5a4d", ink: "#ffffff" };

/** The team's color; a neutral brown with no team, or one this list doesn't know. */
export function teamColor(team: string | null): TeamColor {
  const key = (team ?? "").toUpperCase();
  const code = Object.hasOwn(ALIAS, key) ? (ALIAS[key] ?? key) : key;
  const fill = Object.hasOwn(FILL, code) ? FILL[code] : undefined;
  if (fill === undefined) return NONE;
  return { fill, ink: DARK_INK.has(code) ? "#1a1210" : "#ffffff" };
}

/** The brightest teams, darker: as a wash behind text their own color is too light. */
const WASH: Readonly<Record<string, string>> = {
  PIT: "#8f6c00",
  NO: "#7d6b45",
  LV: "#6d7478",
  SEA: "#3f7d14",
};

/** The color for a wash behind a row or card: words on it stay at 4.5:1 or better. */
export function teamWash(team: string | null): string {
  return WASH[(team ?? "").toUpperCase()] ?? teamColor(team).fill;
}

/** The darkest teams, and how much of the page's text color a bar of theirs takes on, in
 * percent: enough to stand out from a dark card. On a light one they already do. */
const LIFT: Readonly<Record<string, number>> = {
  ARI: 22,
  ATL: 21,
  BAL: 22,
  BUF: 32,
  DAL: 17,
  GB: 10,
  HOU: 21,
  IND: 11,
  JAX: 13,
  LAR: 17,
  MIN: 17,
  NE: 12,
  NYG: 19,
  PHI: 6,
  SF: 28,
  TB: 21,
  WAS: 26,
};
const LIFT_NONE = 20;

/** The team's color for a bar on a card, 3:1 or better against it on both page colors, as
 * its two parts: the color, and how much of the text color goes in. */
export function teamBar(team: string | null): { readonly fill: string; readonly lift: number } {
  const key = (team ?? "").toUpperCase();
  const known = Object.hasOwn(FILL, ALIAS[key] ?? key);
  return { fill: teamWash(team), lift: known ? (LIFT[ALIAS[key] ?? key] ?? 0) : LIFT_NONE };
}
