/** Head-to-head numbers for one team, from the server's pair records. No browser
 * globals: the view passes in what the server sent. */
import type { PairOut } from "../core/api.gen";

export interface VersusRow {
  readonly opponent: number;
  readonly wins: number;
  readonly losses: number;
  readonly ties: number;
  readonly pointsFor: number;
  readonly pointsAgainst: number;
  readonly games: number;
  /** Positive: `team` has won that many in a row against this opponent; negative: lost. */
  readonly streak: number;
  /** Wins plus half the ties, over games. */
  readonly winShare: number;
}

/** Every opponent `team` has played, most games first, then the lower team number. */
export function versus(pairs: readonly PairOut[], team: number): VersusRow[] {
  const rows: VersusRow[] = [];
  for (const pair of pairs) {
    const mine = pair.teamA === team;
    if (!mine && pair.teamB !== team) continue;
    const wins = mine ? pair.winsA : pair.winsB;
    const losses = mine ? pair.winsB : pair.winsA;
    const games = wins + losses + pair.ties;
    if (games === 0) continue;
    rows.push({
      opponent: mine ? pair.teamB : pair.teamA,
      wins,
      losses,
      ties: pair.ties,
      pointsFor: mine ? pair.pointsA : pair.pointsB,
      pointsAgainst: mine ? pair.pointsB : pair.pointsA,
      games,
      streak: mine ? pair.streak : -pair.streak,
      winShare: (wins + pair.ties / 2) / games,
    });
  }
  return rows.sort((a, b) => b.games - a.games || a.opponent - b.opponent);
}

/** The opponents with at least `minGames` games: the one `team` does worst against
 * (the nemesis) and best against (the favorite victim). `null` when no one qualifies,
 * and no two roles go to the same opponent. */
export function extremes(
  rows: readonly VersusRow[],
  minGames = 2,
): { nemesis: VersusRow | null; victim: VersusRow | null } {
  const sorted = rows
    .filter((row) => row.games >= minGames)
    .sort(
      (a, b) =>
        a.winShare - b.winShare ||
        b.pointsAgainst - b.pointsFor - (a.pointsAgainst - a.pointsFor) ||
        a.opponent - b.opponent,
    );
  const nemesis = sorted.find((row) => row.winShare < 0.5) ?? null;
  const victim = [...sorted].reverse().find((row) => row.winShare > 0.5) ?? null;
  return { nemesis, victim };
}

/** "5-2" or "5-2-1" when there were ties. */
export function recordText(row: Pick<VersusRow, "wins" | "losses" | "ties">): string {
  const base = `${row.wins}-${row.losses}`;
  return row.ties > 0 ? `${base}-${row.ties}` : base;
}

/** "W3" (won the last three), "L1", or "-" after a tie. */
export function streakText(streak: number): string {
  if (streak === 0) return "-";
  return `${streak > 0 ? "W" : "L"}${Math.abs(streak)}`;
}

/** Opponents with enough games for a share card, most games first. */
export const rivals = (rows: readonly VersusRow[]): readonly VersusRow[] =>
  rows.filter((row) => row.games >= 2);

/** The record against everyone together. */
export function overall(rows: readonly VersusRow[]): Pick<VersusRow, "wins" | "losses" | "ties"> {
  const sum = (of: "wins" | "losses" | "ties"): number =>
    rows.reduce((all, row) => all + row[of], 0);
  return { wins: sum("wins"), losses: sum("losses"), ties: sum("ties") };
}
