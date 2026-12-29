/** The awards shelf's words (issue #2277): the same names as the Week recap's awards. */
import type { AwardsOut, ShelfOut } from "../core/api.gen";
import { plural } from "./plural";

export interface AwardKind {
  readonly title: string;
  /** Nothing to be glad of: left out of a shared picture unless ticked. */
  readonly bad?: true;
}

export const AWARD_KINDS: Readonly<Record<string, AwardKind>> = {
  high_score: { title: "Highest score" },
  top_starter: { title: "Best starter" },
  luckiest_win: { title: "Luckiest win" },
  low_score: { title: "Lowest score", bad: true },
  left_on_bench: { title: "Most points left on the bench", bad: true },
  toughest_loss: { title: "Toughest loss", bad: true },
};

export const weeksSaid = (weeks: readonly number[]): string => {
  const last = weeks.at(-1);
  if (weeks.length < 2) return `week ${last ?? ""}`;
  return `weeks ${weeks.slice(0, -1).join(", ")} and ${last}`;
};

/** One finding for the top of the page: who has had the toughest luck, else who has led
 * the scoring most; `null` when no one stands out. */
export function finding(awards: AwardsOut): string | null {
  const name = (team: number): string =>
    awards.teams.find((t) => t.team === team)?.name ?? `Team ${team}`;
  const weeks = awards.finishedWeeks.length;
  // A tough loss is the best score of the week's losers (story/facts.py).
  for (const [kind, words] of [
    ["toughest_loss", (n: number) => `has had the worst luck: ${n} tough losses`],
    ["high_score", (n: number) => `has had the week's top score most often: ${n} times`],
  ] as const) {
    const leader = awards.leaders.find((l) => l.kind === kind);
    const [team, more] = leader?.teams ?? [];
    if (leader === undefined || team === undefined || more !== undefined) continue;
    if (leader.count > 1) return `${name(team)} ${words(leader.count)} in ${weeks} weeks.`;
  }
  return null;
}

export const totalSaid = (shelf: ShelfOut): string => plural(shelf.total, "award");
