/** The page's columns and sentences. What happened only (docs/CLAIMS.md). */
import type { FiguresOut } from "../core/api.gen";

export const HEADING = "How offenses play";
export const LINE = "Fast or slow, pass or run, and who gets the ball.";
export const CLOSE =
  "Seconds is the game clock between plays while the score is close: a win chance of 20% " +
  "to 80%. Fewer is faster. “Vs usual” is how much more a team passes than is usual in " +
  "the same spots.";
export const FEW = "Four games are few: read them beside the season.";
export const CREDIT = "Plays from nflverse (CC BY 4.0).";
export const NOT_YET = "No plays counted yet. Try again tomorrow.";

export type Key = Exclude<keyof FiguresOut, "games">;

export interface Column {
  readonly key: Key;
  readonly short: string;
  readonly long: string;
  readonly unit: "" | "%" | "s";
}

export const COLUMNS: readonly Column[] = [
  { key: "plays", short: "Plays", long: "Plays a game", unit: "" },
  { key: "pace", short: "Seconds", long: "Seconds between plays", unit: "s" },
  { key: "passShare", short: "Pass", long: "Pass share", unit: "%" },
  { key: "overExpected", short: "Vs usual", long: "Pass share against usual", unit: "%" },
  { key: "points", short: "Points", long: "Points a game", unit: "" },
  { key: "sacks", short: "Sacks", long: "Sacks a game", unit: "" },
  { key: "wrShare", short: "To WR", long: "Targets to wide receivers", unit: "%" },
  { key: "teShare", short: "To TE", long: "Targets to tight ends", unit: "%" },
  { key: "rbShare", short: "To RB", long: "Targets to running backs", unit: "%" },
  { key: "firstBackShare", short: "Top back", long: "First back's share of carries", unit: "%" },
];

export function shown(value: number | null, column: Column): string {
  if (value === null) return "–";
  const sign = column.key === "overExpected" && value > 0 ? "+" : "";
  return `${sign}${value}${column.unit === "%" ? "%" : ""}`;
}
