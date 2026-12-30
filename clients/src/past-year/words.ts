/** The words of Draft a past year that are worked out, and nothing of what they look like. */
import type {
  PastYearPick,
  PastYearResult,
  PastYearSeason,
  PastYearStanding,
} from "../core/api.gen";
import { place } from "../rewind/load";

/** The server keeps this many. */
export const MOST_KEPT = 20;

export const teamName = (seat: number, mine: number): string =>
  seat === mine ? "You" : `Team ${seat}`;

export const points = (value: number): string => value.toFixed(1);

/** "8-6", or "8-5-1" with a tie. */
export function record(row: Pick<PastYearStanding, "wins" | "losses" | "ties">): string {
  return `${row.wins}-${row.losses}${row.ties > 0 ? `-${row.ties}` : ""}`;
}

/** "7 past years drafted, 2 titles." Only the last twenty are kept. */
export function beforeLine(before: readonly PastYearResult[]): string {
  const titles = before.filter((b) => b.place === 1).length;
  const drafted =
    before.length === MOST_KEPT
      ? `Your last ${MOST_KEPT} past years`
      : `${before.length} past ${before.length === 1 ? "year" : "years"} drafted`;
  if (titles === 0) return `${drafted}, no title yet.`;
  return `${drafted}, ${titles} ${titles === 1 ? "title" : "titles"}.`;
}

/** "RB12": where he finished at his position, or that he never played. */
export const finished = (pick: PastYearPick): string =>
  pick.finished === null ? "didn't play" : `${pick.position}${pick.finished}`;

/** "Drafted as RB5, finished RB12" */
export const fromTo = (pick: PastYearPick): string =>
  `Drafted as ${pick.position}${pick.draftedAs}, ${pick.finished === null ? "" : "finished "}${finished(pick)}`;

/** The headline of the end. */
export function endLine(season: PastYearSeason, teams: number): string {
  return season.place === 1 ? "You won the title" : `You came ${place(season.place)} of ${teams}`;
}

export const SCORING_WORDS = { ppr: "PPR", half: "Half PPR", std: "Standard" } as const;
