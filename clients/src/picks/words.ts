/** The Picks page's words. */
import type { PickGame, PicksOut, TallyOut } from "../core/api.gen";

const PLAYOFFS: Readonly<Record<number, string>> = {
  19: "Wild card",
  20: "Divisional",
  21: "Conference championships",
  22: "Super Bowl",
};

export const weekName = (week: number): string => PLAYOFFS[week] ?? `Week ${week}`;

/** "11 of 16, the favorites had 10". */
export function scored(tally: TallyOut): string {
  return `${tally.right} of ${tally.of}, the favorites had ${tally.favoriteRight}`;
}

/** The lines over the games, once a game you picked has finished. */
export function tallyLines(picks: PicksOut): string[] {
  const { thisWeek, seasonTally, longestRun, week } = picks;
  const lines: string[] = [];
  if (thisWeek.of > 0) {
    const sure =
      thisWeek.points > thisWeek.right ? `, ${thisWeek.points} points with your sure game` : "";
    lines.push(`${weekName(week)}: ${scored(thisWeek)}${sure}.`);
  }
  if (seasonTally.of > 0) {
    lines.push(`Season: ${scored(seasonTally)}. Longest run: ${longestRun}.`);
  }
  return lines;
}

export function favoredLine(game: PickGame, team: string): string {
  return game.favorite === team && game.by !== null ? `Favored by ${game.by}` : "";
}

/** The season's last game is over: nothing is left to pick until the next one. */
export const isOver = ({ week, games }: PicksOut): boolean =>
  weekName(week) === "Super Bowl" && games.every((g) => g.winner !== null);

/** How a finished game went for you; `null` while it has no result. */
export function outcome(game: PickGame): "Right" | "Wrong" | "Tie" | "No pick" | null {
  if (game.winner === null) return null;
  if (game.pick === null) return "No pick";
  if (game.winner === "tie") return "Tie";
  return game.pick === game.winner ? "Right" : "Wrong";
}

export function kickoffWords(kickoff: string): string {
  return new Date(kickoff).toLocaleString(undefined, {
    weekday: "short",
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

export function stateLine(game: PickGame): string {
  if (game.awayScore !== null && game.homeScore !== null) {
    const score = `${game.away} ${game.awayScore}, ${game.home} ${game.homeScore}`;
    return game.state === "on" ? `On now: ${score}` : `Final: ${score}`;
  }
  if (game.state === "postponed") return "Postponed. Your pick stays.";
  if (game.state === "canceled") return "Canceled";
  return kickoffWords(game.kickoff);
}

/** How many games may still be picked and aren't. */
export const leftToPick = (picks: PicksOut): number =>
  picks.games.filter((g) => g.open && g.pick === null).length;
