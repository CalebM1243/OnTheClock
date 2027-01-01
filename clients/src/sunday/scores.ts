/**
 * What Sunday on the TV shows, worked out from the lineup answer's `around`: the cards, the
 * closest game, the two turns of a large league, the best scores and how often to read.
 */
import type { AroundOut, LineupOut, TeamScoreOut } from "../core/api.gen";
import { counted, LIVE_MS, livePaceMs } from "../league/live-pace";
import type { Platform } from "../league/load";

/** A game's two sides, or one team that plays nobody (a guillotine league). */
export type Card = readonly [TeamScoreOut] | readonly [TeamScoreOut, TeamScoreOut];

/** This many teams or more are shown in two turns. */
export const TURNS_FROM = 18;
export const TURN_MS = 20_000;
/** A score that moved this recently means games are on. */
export const MOVING_MS = 10 * 60_000;
/** Once every game is over there is nothing to read until another week. */
export const OVER_MS = 12 * 60 * 60_000;

export function cardsOf(around: AroundOut): Card[] {
  const games: Card[] = around.games.map((game) => [game.first, game.second]);
  const playing = new Set(games.flatMap((card) => card.map((side) => side.teamId)));
  const alone = around.ranked.filter((side) => !playing.has(side.teamId));
  return [...games, ...alone.map((side): Card => [side])];
}

/** How far a game is from a toss-up: a game still open comes before a finished one. */
function spread(card: Card): number {
  const [a, b] = card;
  if (b === undefined) return Number.POSITIVE_INFINITY;
  const done = a.left === 0 && b.left === 0 ? 1_000_000 : 0;
  if (a.chance !== null && done === 0) return Math.abs(a.chance - 0.5);
  if (a.points === null || b.points === null) return done + 100_000;
  return done + 1 + Math.abs(a.points - b.points);
}

/** The closest game, which is drawn largest; null where nobody plays anybody. */
export function closest(cards: readonly Card[]): Card | null {
  const games = cards.filter((card) => card.length === 2);
  return games.sort((a, b) => spread(a) - spread(b))[0] ?? null;
}

/** The cards of each turn: one turn, or two halves for a large league. The closest game
 * stays on both. */
export function turnsOf(
  cards: readonly Card[],
  idle: number,
): { readonly lead: Card | null; readonly turns: readonly (readonly Card[])[] } {
  const lead = closest(cards);
  const rest = cards.filter((card) => card !== lead);
  const teams = cards.reduce((sum, card) => sum + card.length, idle);
  if (teams < TURNS_FROM) return { lead, turns: [rest] };
  const half = Math.ceil(rest.length / 2);
  return { lead, turns: [rest.slice(0, half), rest.slice(half)] };
}

/** The three best scores so far, best first. */
export function bestOf(around: AroundOut): TeamScoreOut[] {
  return cardsOf(around)
    .flat()
    .filter((side) => side.points !== null && side.points > 0)
    .sort((a, b) => (b.points ?? 0) - (a.points ?? 0))
    .slice(0, 3);
}

export function allOver(around: AroundOut): boolean {
  const sides = cardsOf(around).flat();
  return sides.length > 0 && sides.every((side) => side.left === 0);
}

/** Every score in the answer, to tell whether any has moved. */
export const pointsOf = (lineup: LineupOut): string =>
  lineup.around === undefined
    ? ""
    : cardsOf(lineup.around)
        .flat()
        .map((side) => `${side.teamId}:${side.points ?? ""}`)
        .sort()
        .join(" ");

/** Milliseconds until the next read; null for the usual five minutes. */
export function sundayPace(
  lineup: LineupOut,
  platform: Platform,
  now: number,
  movedAt: number,
): number | null {
  const { around } = lineup;
  if (around !== undefined && allOver(around)) return OVER_MS;
  const own = livePaceMs(lineup, platform, now);
  if (own !== null) return own;
  // My own game may be done, or not begun, while others are on.
  const moves = platform === "sleeper" || counted(lineup);
  return moves && now - movedAt < MOVING_MS ? LIVE_MS : null;
}

/** A phone's list: your own game first, taken out of where it stood. A turn that leaves it
 * out still has it. */
export function yoursFirst(
  cards: readonly Card[],
  mine: string | undefined,
  lead: Card | null,
  rest: readonly Card[],
): { readonly first: Card | null; readonly lead: Card | null; readonly rest: readonly Card[] } {
  const first = cards.find((card) => card.some((side) => side.teamId === mine)) ?? null;
  return {
    first,
    lead: lead === first ? null : lead,
    rest: rest.filter((card) => card !== first),
  };
}
