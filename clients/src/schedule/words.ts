/** The schedule's words. Facts only: nothing here says a game is easy or hard. */
import type { FixtureOut } from "../core/api.gen";
import { CLUBS } from "../teams/clubs";

export const WEEKS: readonly number[] = Array.from({ length: 18 }, (_, i) => i + 1);
/** The weeks most fantasy leagues play their playoffs in. */
export const PLAYOFF_WEEKS: readonly number[] = [15, 16, 17];
export const PLAYOFF_HEADING = "Most leagues' playoffs";

export type Span = "all" | "ahead" | "playoffs";
export const SPANS: readonly (readonly [Span, string])[] = [
  ["all", "All"],
  ["ahead", "From now on"],
  ["playoffs", "15 to 17"],
];

/** The weeks a choice shows; "from now on" is every week before the season starts. */
export function weeksOf(span: Span, now: number | null): readonly number[] {
  if (span === "playoffs") return PLAYOFF_WEEKS;
  return span === "ahead" && now !== null ? WEEKS.filter((w) => w >= now) : WEEKS;
}

export const clubName = (code: string): string => CLUBS.find((c) => c.code === code)?.name ?? code;

/** "@KC", "vs KC", "vs KC, neutral" or "Bye". */
export function shortWords(game: FixtureOut | null): string {
  if (game === null) return "Bye";
  if (game.neutral) return `vs ${game.opponent}, neutral`;
  return game.home ? `vs ${game.opponent}` : `@${game.opponent}`;
}

/** The same, said in full: "away at Chiefs". */
export function fullWords(game: FixtureOut | null): string {
  if (game === null) return "bye week";
  const other = clubName(game.opponent);
  if (game.neutral) return `against ${other} at a neutral site`;
  return game.home ? `home against ${other}` : `away at ${other}`;
}
