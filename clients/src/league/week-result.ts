/** Whether a week is worth posting about, and what the headline says (issue #1180): a
 * win, or a loss with the 2nd or 3rd best score of a league of eight or more teams. Never
 * another loss, a tie, a bye or a guillotine week. */
import type { StorySideOut, WeekStory } from "../core/api.gen";
import { pts } from "./pts";

export interface WeekResult {
  readonly won: boolean;
  readonly mine: StorySideOut;
  readonly theirs: StorySideOut;
  readonly headline: readonly string[];
  /** Both weeks' points, mine first, once a two-week matchup is decided: the winner and
   * the margin are of both weeks, so this week's own points would not fit them. */
  readonly totals: readonly [number, number] | null;
}

const BIG_LEAGUE = 8;
const ORDINAL: Readonly<Record<number, string>> = { 2: "2nd", 3: "3rd" };

/** A margin under 5 is never rounded up to read "by 5.0". */
function points(n: number): string {
  if (n === 1) return "1 point";
  return `${n < 5 && Number(pts(n)) >= 5 ? n.toFixed(2) : pts(n)} points`;
}

/** 1 for the week's best score; equal scores share a place. */
function place(story: WeekStory, score: number): number {
  return 1 + story.table.filter((line) => (line.points ?? -Infinity) > score).length;
}

/** `rank`: this week's place, 0 where it says nothing of the result (two weeks). */
function headline(won: boolean, margin: number, rank: number): readonly string[] {
  if (!won) return [`${ORDINAL[rank] ?? ""}-best score.`, "Still lost."];
  if (margin < 5) return ["Survived", `by ${points(margin)}`];
  if (margin >= 30) return ["Never close"];
  if (rank === 1) return ["Best score", "in the league"];
  return ["Won", `by ${points(margin)}`];
}

export function weekResult(story: WeekStory, team: number): WeekResult | null {
  if (story.guillotine) return null;
  const game = story.games.find((g) => g.first.team === team || g.second.team === team);
  if (game === undefined || game.winner === null) return null;
  const [mine, theirs] =
    game.first.team === team ? [game.first, game.second] : [game.second, game.first];
  const won = game.winner === team;
  const { half, totalFirst, totalSecond } = game;
  const both = half === 2 && typeof totalFirst === "number" && typeof totalSecond === "number";
  const flip = game.first.team !== team;
  const totals: WeekResult["totals"] = !both
    ? null
    : flip
      ? [totalSecond, totalFirst]
      : [totalFirst, totalSecond];
  const rank = both ? 0 : place(story, mine.points);
  if (!won && (story.table.length < BIG_LEAGUE || ORDINAL[rank] === undefined)) return null;
  // Points are hundredths; the difference of two of them is not quite.
  const margin = Math.round(game.margin * 100) / 100;
  return { won, mine, theirs, headline: headline(won, margin, rank), totals };
}
