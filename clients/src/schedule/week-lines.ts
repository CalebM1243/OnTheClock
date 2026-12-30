/** This week's game of each club in a few words, for the club list (issue #3079). */
import type { NflScheduleOut } from "../core/api.gen";

/** By club: "at MIA", "vs HOU", "Bye". Nothing outside the season. */
export function weekLines(schedule: NflScheduleOut | null): ReadonlyMap<string, string> {
  const week = schedule?.week ?? null;
  if (schedule === null || week === null) return new Map();
  return new Map(
    schedule.clubs.map((club) => {
      const game = club.weeks[week - 1] ?? null;
      if (game === null) return [club.team, "Bye"];
      return [club.team, `${game.home || game.neutral ? "vs" : "at"} ${game.opponent}`];
    }),
  );
}
