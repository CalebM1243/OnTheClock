/**
 * A team's games so far, from the season card's lineup figures: each week's own score,
 * who it played and what that team scored the same week. It reads nothing new.
 */
import type { RegretOut, WeekStory } from "../core/api.gen";

export type Result = "W" | "L" | "T";

export interface SeasonGame {
  readonly week: number;
  readonly points: number;
  readonly opponent: number;
  readonly against: number;
  readonly result: Result;
}

const resultOf = (points: number, against: number): Result =>
  points > against ? "W" : points < against ? "L" : "T";

/** Every team's games by team number, oldest first; empty where opponents are not known. */
export function seasonGames(regret: RegretOut | null | undefined): Map<number, SeasonGame[]> {
  const games = new Map<number, SeasonGame[]>();
  if (regret === null || regret === undefined || !regret.opponentsKnown) return games;
  const scored = new Map<string, number>();
  for (const team of regret.teams)
    for (const week of team.weeks) scored.set(`${team.team}:${week.week}`, week.actual);
  for (const team of regret.teams) {
    const own: SeasonGame[] = [];
    for (const week of team.weeks) {
      if (week.opponent === null) continue;
      const against = scored.get(`${week.opponent}:${week.week}`);
      if (against === undefined) continue;
      own.push({
        week: week.week,
        points: week.actual,
        opponent: week.opponent,
        against,
        result: resultOf(week.actual, against),
      });
    }
    games.set(
      team.team,
      own.sort((a, b) => a.week - b.week),
    );
  }
  return games;
}

const WORD: Record<Result, string> = { W: "won", L: "lost", T: "tied" };

/** "Last 3 games: won, lost, won", oldest first, for a reader that can't see the marks. */
export function formWords(games: readonly SeasonGame[]): string {
  const count = games.length;
  return `Last ${count === 1 ? "game" : `${count} games`}: ${games.map((game) => WORD[game.result]).join(", ")}`;
}

export interface NextGame {
  readonly week: number;
  readonly opponent: number;
}

/** Who each team plays in the week after the newest recap, by team number. */
export function nextGames(story: WeekStory | null | undefined): Map<number, NextGame> {
  const next = new Map<number, NextGame>();
  if (story === null || story === undefined) return next;
  const week = story.week + 1;
  for (const game of story.nextGames ?? []) {
    next.set(game.first, { week, opponent: game.second });
    next.set(game.second, { week, opponent: game.first });
  }
  return next;
}
