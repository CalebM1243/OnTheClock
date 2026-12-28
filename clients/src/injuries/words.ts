/** The injury report's words and filters. Facts from the report only, nothing about what
 * to do with them. */
import type { InjuredPlayer, InjuryGame } from "../core/api.gen";
import { nameKey } from "../core/owners";

export type Mark = InjuredPlayer["practice"][number];

/** The sign beside each word; the word carries the meaning, never the sign or a color. */
export const MARKS: Readonly<Record<Mark, readonly [sign: string, word: string]>> = {
  full: ["●", "Full"],
  limited: ["◐", "Limited"],
  none: ["○", "No practice"],
  resting: ["–", "Resting"],
  unknown: ["?", "Not known"],
  later: ["·", "Not in yet"],
};

export const POSITIONS = ["All", "QB", "RB", "WR", "TE", "K"] as const;
export type Position = (typeof POSITIONS)[number];

export const FIRST_IN_SEPTEMBER = "The first report comes in September.";

/** What stands in place of the list when no report has been read for the week. */
export function notYet(week: number, now: number): string {
  const month = new Date(now).getMonth();
  return month >= 2 && month <= 7
    ? FIRST_IN_SEPTEMBER
    : `The first report for week ${week} isn't in yet.`;
}

/** "Wed", from "2026-12-30". */
export function dayWord(day: string): string {
  const at = Date.parse(`${day}T12:00:00Z`);
  if (Number.isNaN(at)) return "";
  return new Intl.DateTimeFormat("en-US", { weekday: "short", timeZone: "UTC" }).format(at);
}

/** "Sunday 3:25 PM", in the reader's own time zone. */
export function timeWords(at: string): string {
  const when = Date.parse(at);
  if (Number.isNaN(when)) return "";
  const day = new Intl.DateTimeFormat("en-US", { weekday: "long" }).format(when);
  const time = new Intl.DateTimeFormat("en-US", { hour: "numeric", minute: "2-digit" });
  return `${day} ${time.format(when)}`;
}

/** Whether the newest day anything is known of was one he missed. */
export function missedLatest(player: InjuredPlayer): boolean {
  const known = player.practice.filter((mark) => mark !== "later" && mark !== "unknown");
  return known.at(-1) === "none";
}

export interface Filters {
  readonly position: Position;
  readonly missed: boolean;
}

export function passes(player: InjuredPlayer, filters: Filters): boolean {
  const position = player.position === "FB" ? "RB" : player.position;
  if (filters.position !== "All" && position !== filters.position) return false;
  return !filters.missed || missedLatest(player);
}

/** A platform's code for a club, where it isn't the one the server's list uses. */
const CLUB_ALIASES: Readonly<Record<string, string>> = { WSH: "WAS", JAC: "JAX", LA: "LAR" };

/** A player as the league's rosters can be matched to: by name and club. */
export const playerKey = (name: string, team: string | null): string =>
  `${nameKey(name)}|${CLUB_ALIASES[team ?? ""] ?? team ?? ""}`;

export interface Row {
  readonly game: InjuryGame;
  readonly player: InjuredPlayer;
}

/** The listed players who are on the person's roster, in order of kickoff. */
export function yourRows(
  games: readonly InjuryGame[],
  mine: ReadonlySet<string>,
  filters: Filters,
): readonly Row[] {
  return games.flatMap((game) =>
    game.players
      .filter((p) => mine.has(playerKey(p.name, p.team)) && passes(p, filters))
      .map((player) => ({ game, player })),
  );
}
