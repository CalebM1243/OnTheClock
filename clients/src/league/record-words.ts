/** The record book in words (issue #2202): each record's name, and who set it and when. */
import type { MarkOut, RecordBookOut } from "../core/api.gen";
import { teamLabel } from "./names";

export interface RecordKind {
  readonly title: string;
  /** How the number reads: "198.40 points". */
  readonly value: (value: number) => string;
}

const points = (v: number): string => `${v.toFixed(2)} points`;
const margin = (v: number): string => `by ${v.toFixed(2)}`;

export const KINDS: Readonly<Partial<Record<string, RecordKind>>> = {
  most_week: { title: "Most points in a week", value: points },
  fewest_week: { title: "Fewest points in a week", value: points },
  biggest_win: { title: "Biggest win", value: margin },
  closest_win: { title: "Closest win", value: margin },
  most_in_loss: { title: "Most points in a loss", value: points },
  fewest_in_win: { title: "Fewest points in a win", value: points },
  highest_game: { title: "Highest-scoring game", value: points },
  lowest_game: { title: "Lowest-scoring game", value: points },
  most_season: { title: "Most points in a season", value: points },
  fewest_season: { title: "Fewest points in a season", value: points },
  best_start: { title: "Best start", value: (v) => `${v} wins in a row` },
};

/** The team by the name it had that season, with today's in brackets when it changed. */
export function nameThen(book: RecordBookOut, team: number, season: number): string {
  const now = teamLabel(book.teamNames, team);
  const then = book.seasonNames[String(season)]?.[String(team)];
  const name = then === undefined || then === now ? now : `${then} (${now})`;
  return team === book.myTeam ? `${name} (you)` : name;
}

/** "Week 6, 2024", or "2024" for a season. */
export function when(mark: MarkOut): string {
  return mark.week === null ? String(mark.season) : `Week ${mark.week}, ${mark.season}`;
}

/** The two scores of the game, the holder's first: "198.40 to 120.00 against Team 3". */
export function against(book: RecordBookOut, mark: MarkOut): string {
  if (mark.other === null || mark.points === null || mark.otherPoints === null) return "";
  return (
    `${mark.points.toFixed(2)} to ${mark.otherPoints.toFixed(2)} ` +
    `against ${nameThen(book, mark.other, mark.season)}`
  );
}

/** What the page says of where the numbers come from. */
export function sourceWords(book: RecordBookOut, espn: boolean): string {
  const since = espn ? `Games the extension has sent, since ${book.firstSeason}.` : "";
  const rules =
    book.otherRules.length === 0
      ? ""
      : `Scoring or starting spots were different in ${book.otherRules.join(", ")}.`;
  return ["Regular season weeks only.", since, rules].filter((s) => s !== "").join(" ");
}
