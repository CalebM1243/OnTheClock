/**
 * "This or that" (#2711): the person's list made from "which would you rather have?".
 * Simple insertion with no hidden scores: neighbours are asked about from the top, and when
 * the lower one wins he moves above the other and meets whoever is above him next, until he
 * loses. No pair is asked twice, so it always ends and the last answer wins.
 *
 * Pure: the whole state is the starting list and the answers, so undo is one answer less
 * and a page opened again replays them.
 */
import { inOrder } from "../core/list-order";

/** "keep": the upper one; "up": the lower one; "skip": can't choose. */
export type Answer = "keep" | "up" | "skip";

export interface Pair {
  readonly upper: string;
  readonly lower: string;
}

export interface State {
  /** The players in the order the answers have made. */
  readonly list: readonly string[];
  /** The pair to ask now; null when every neighbouring pair is answered. */
  readonly next: Pair | null;
}

const key = (a: string, b: string): string => (a < b ? `${a} ${b}` : `${b} ${a}`);

function nextPair(
  list: readonly string[],
  asked: ReadonlySet<string>,
  climber: string | null,
): Pair | null {
  const at = climber === null ? 0 : list.indexOf(climber);
  const above = list[at - 1];
  if (climber !== null && above !== undefined && !asked.has(key(above, climber))) {
    return { upper: above, lower: climber };
  }
  for (let i = 0; i + 1 < list.length; i += 1) {
    const upper = list[i] as string;
    const lower = list[i + 1] as string;
    if (!asked.has(key(upper, lower))) return { upper, lower };
  }
  return null;
}

/** Where the answers leave `start`. */
export function replay(start: readonly string[], answers: readonly Answer[]): State {
  const list = [...start];
  const asked = new Set<string>();
  let climber: string | null = null;
  let next = nextPair(list, asked, climber);
  for (const answer of answers) {
    if (next === null) break;
    const { upper, lower } = next;
    asked.add(key(upper, lower));
    climber = null;
    if (answer === "up") {
      list.splice(list.indexOf(lower), 1);
      list.splice(list.indexOf(upper), 0, lower);
      climber = lower;
    }
    next = nextPair(list, asked, climber);
  }
  return { list, next };
}

export interface Ranked {
  readonly playerId: string;
  readonly position: string | null;
  readonly valueRank: number;
}

/** Who is asked about, in the order to start from: the person's own, then our ranking.
 * `position` null: everybody. `avoid`: players they never want on the list. */
export function startList(
  players: readonly Ranked[],
  mine: readonly string[],
  avoid: ReadonlySet<string>,
  position: string | null,
  depth: number,
): string[] {
  const pool = players
    .filter((p) => (position === null || p.position === position) && !avoid.has(p.playerId))
    .sort((a, b) => a.valueRank - b.valueRank);
  return inOrder(pool, mine, (p) => p.playerId)
    .slice(0, depth)
    .map((p) => p.playerId);
}

/** My list afterwards: the players asked about take the places they already held, in their
 * new order; those not on the list yet join below. Everybody else stays put. */
export function merged(
  mine: readonly string[],
  start: readonly string[],
  sorted: readonly string[],
): string[] {
  const listed = new Set(mine);
  const asked = new Set(sorted);
  let taken = 0;
  return [...mine, ...start.filter((id) => !listed.has(id))].map((id) =>
    asked.has(id) ? (sorted[taken++] as string) : id,
  );
}

export interface Change {
  readonly playerId: string;
  /** Places count from 1. */
  readonly from: number;
  readonly to: number;
}

/** Everyone whose place differs, in the new order. */
export function changes(before: readonly string[], after: readonly string[]): Change[] {
  const was = new Map(before.map((id, at) => [id, at + 1]));
  return after.flatMap((playerId, at) => {
    const from = was.get(playerId) ?? at + 1;
    return from === at + 1 ? [] : [{ playerId, from, to: at + 1 }];
  });
}
