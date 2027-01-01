/**
 * What the prep board shows, decided from the server's rows: tiers, the position and
 * search filters, the sleepers and overvalued lists, the ADP movers. Plain functions,
 * no browser: the page only draws what these return.
 */
import type { BoardOut, BoardPlayer, NoteOut, RosterRequirements } from "../core/api.gen";
import { drafted } from "../core/drafted";
import { bareId } from "../core/player-id";
import { roundPick } from "../core/round-pick";

export const POSITIONS = ["QB", "RB", "WR", "TE", "K", "DEF"] as const;
export type PositionFilter = "all" | (typeof POSITIONS)[number];

export interface Tier {
  readonly number: number;
  readonly players: readonly BoardPlayer[];
}

/** The rows that pass the position filter and the search text (a name or team). */
export function visible(
  players: readonly BoardPlayer[],
  position: PositionFilter,
  query: string,
): BoardPlayer[] {
  const needle = query.trim().toLowerCase();
  return players.filter(
    (p) =>
      (position === "all" || p.position === position) &&
      (needle === "" ||
        p.name.toLowerCase().includes(needle) ||
        (p.team ?? "").toLowerCase() === needle),
  );
}

/** The server numbers a rookie list's tiers as in the list of every player: here from 1. */
function fromOne(players: readonly BoardPlayer[], of: (p: BoardPlayer) => number) {
  const used = [...new Set(players.map(of))].filter((n) => n > 0).sort((a, b) => a - b);
  return (p: BoardPlayer): number => (of(p) > 0 ? used.indexOf(of(p)) + 1 : of(p));
}

/** The board of a rookie draft: only positions the league has a spot for, tiers from 1. */
export function rookieBoard(board: BoardOut, slots: RosterRequirements["slots"]): BoardOut {
  const players = board.players.filter((p) => drafted(slots, p.position));
  const overall = fromOne(players, (p) => p.overallTier);
  const own = new Map(
    POSITIONS.map((position) => [
      position as string,
      fromOne(
        players.filter((p) => p.position === position),
        (p) => p.positionTier,
      ),
    ]),
  );
  return {
    ...board,
    players: players.map((p) => ({
      ...p,
      overallTier: overall(p),
      positionTier: own.get(p.position ?? "")?.(p) ?? p.positionTier,
    })),
  };
}

/** The rows in tiers: overall tiers when every position shows, a position's own tiers
 * when one is chosen. Tiers keep the server's order, best first. */
export function tiersOf(players: readonly BoardPlayer[], position: PositionFilter): Tier[] {
  const tiers: Tier[] = [];
  for (const player of players) {
    const number = position === "all" ? player.overallTier : player.positionTier;
    const last = tiers[tiers.length - 1];
    if (last !== undefined && last.number === number) {
      (last.players as BoardPlayer[]).push(player);
    } else {
      tiers.push({ number, players: [player] });
    }
  }
  return tiers;
}

/** Whether the player is listed as not playing (injured reserve, out, or physically unable
 * to perform): the server leaves these out of the tiers (tier 0). */
export function isUnavailable(player: BoardPlayer): boolean {
  return player.overallTier === 0;
}

/** Whether his status says he is not playing, in any letter case. Unlike `isUnavailable`
 * this is also true when the server only badged him (statuses of a season that is over). */
export function listedOut(player: BoardPlayer): boolean {
  return ["IR", "OUT", "PUP"].includes((player.injury ?? "").trim().toUpperCase());
}

export function injuryText(player: BoardPlayer): string {
  const status = player.injury ?? "injured";
  if (player.call !== undefined)
    return `${player.name} is listed ${status}: in the tiers by your own call.`;
  return isUnavailable(player)
    ? `${player.name} is listed ${status}: not in the tiers, whatever his projection says.`
    : `${player.name} was listed ${status} last season: still ranked, check his status.`;
}

export interface Gaps {
  readonly sleepers: BoardPlayer[];
  readonly overvalued: BoardPlayer[];
}

/** A player the room takes late who is also worth having: with a value of 0 or less he is
 * no bargain however late he goes. */
/** The average picks are a newer season's than the points (the new list is out, the new
 * projections aren't), so the two can't be compared. */
export const listIsNewer = (board: BoardOut): boolean =>
  board.standsInFor !== null &&
  typeof board.adpSeason === "string" &&
  board.adpSeason !== board.season;

export const isBargain = (player: BoardPlayer): boolean =>
  player.label === "sleeper" && player.value > 0;

/** Taken before we would, and inside a draft of `picks` picks: one the room takes after the
 * last pick costs nobody anything. */
export const isOverpriced = (player: BoardPlayer, picks: number): boolean =>
  player.label === "overvalued" && player.adp !== null && player.adp <= picks;

/** Players the room takes much later than the model would (sleepers, the biggest gap first),
 * and earlier (overvalued, the earliest usual pick first). `picks`: how many the draft has. */
export function gaps(players: readonly BoardPlayer[], picks = Infinity, limit = 25): Gaps {
  const gap = (p: BoardPlayer): number => p.adpGap ?? 0;
  return {
    sleepers: players
      .filter(isBargain)
      .sort((a, b) => gap(b) - gap(a))
      .slice(0, limit),
    overvalued: players
      .filter((p) => isOverpriced(p, picks))
      .sort((a, b) => (a.adp ?? 0) - (b.adp ?? 0))
      .slice(0, limit),
  };
}

/** In an auction: players worth bidding more for than they are likely to cost, and players
 * likely to cost more than they are worth bidding; the biggest difference first. */
export function priceGaps(
  players: readonly BoardPlayer[],
  priceOf: (player: BoardPlayer) => { price: number; bidUpTo: number } | undefined,
  limit = 25,
): Gaps {
  const spare = (p: BoardPlayer): number => {
    const found = priceOf(p);
    return found === undefined ? 0 : found.bidUpTo - found.price;
  };
  return {
    sleepers: players
      .filter((p) => spare(p) > 0)
      .sort((a, b) => spare(b) - spare(a))
      .slice(0, limit),
    overvalued: players
      .filter((p) => spare(p) < 0)
      .sort((a, b) => spare(a) - spare(b))
      .slice(0, limit),
  };
}

export interface Movers {
  readonly rising: BoardPlayer[];
  readonly falling: BoardPlayer[];
}

/** Whose ADP moved most. A change under one place is noise. */
export function movers(players: readonly BoardPlayer[], limit = 15): Movers {
  const change = (p: BoardPlayer): number => p.adpChange ?? 0;
  return {
    rising: players
      .filter((p) => change(p) >= 1)
      .sort((a, b) => change(b) - change(a))
      .slice(0, limit),
    falling: players
      .filter((p) => change(p) <= -1)
      .sort((a, b) => change(a) - change(b))
      .slice(0, limit),
  };
}

/** "Goes 24 picks later than we rank him", or "" when there is no ADP. */
export function gapText(player: BoardPlayer): string {
  const gap = player.adpGap;
  if (gap === null || player.adp === null) return "";
  const n = Math.round(Math.abs(gap));
  if (n === 0) return "Goes where we rank him";
  return `Goes ${n} pick${n === 1 ? "" : "s"} ${gap > 0 ? "later" : "earlier"} than we rank him`;
}

/** "Up 4 places in 7 days", "Down 2 places", or "" for no move. */
export function changeText(player: BoardPlayer, days: number | null): string {
  const change = player.adpChange;
  if (change === null || Math.abs(change) < 1) return "";
  const n = Math.round(Math.abs(change));
  const span = days === null ? "" : ` in ${days} day${days === 1 ? "" : "s"}`;
  return `${change > 0 ? "Up" : "Down"} ${n} place${n === 1 ? "" : "s"}${span}`;
}

export { roundPick };

export const TAGS = ["target", "avoid", "sleeper", "watch"] as const;
export type Tag = (typeof TAGS)[number];

export const TAG_LABEL: Readonly<Record<Tag, string>> = {
  target: "On my list",
  avoid: "Avoid",
  sleeper: "My bargain",
  watch: "Watch",
};

export interface HurtTargets {
  /** How many players the person has tagged Target, on the board or not. */
  readonly targets: number;
  /** The targets listed out, injured reserve or PUP (not tiered), best value first. */
  readonly out: readonly BoardPlayer[];
}

/** Which of the person's targets are hurt. Questionable and doubtful don't count, and an
 * injured player who isn't a target never does. Tags only select: nothing is reordered. */
export function hurtTargets(
  players: readonly BoardPlayer[],
  notes: ReadonlyMap<string, NoteOut>,
): HurtTargets {
  const targets = [...notes.values()].filter((n) => n.tag === "target");
  const byBare = new Map(players.map((p) => [bareId(p.playerId), p]));
  const out = targets
    .map((n) => byBare.get(bareId(n.playerId)))
    .filter((p): p is BoardPlayer => p !== undefined && isUnavailable(p))
    .sort((a, b) => a.valueRank - b.valueRank);
  return { targets: targets.length, out };
}

/** "1 of the 6 players on your list is out: A (IR).", or "" when none is. */
export function hurtTargetsText(hurt: HurtTargets): string {
  if (hurt.out.length === 0) return "";
  const n = hurt.out.length;
  const names = hurt.out.map((p) => `${p.name}${p.injury ? ` (${p.injury})` : ""}`).join(", ");
  const listed = hurt.targets === 1 ? "player" : "players";
  return `${n} of the ${hurt.targets} ${listed} on your list ${n === 1 ? "is" : "are"} out: ${names}.`;
}

/** His place by value among those who play his position. */
export function positionRank(player: BoardPlayer, players: readonly BoardPlayer[]): number {
  const ahead = players.filter(
    (p) => p.position === player.position && p.valueRank < player.valueRank,
  );
  return ahead.length + 1;
}
