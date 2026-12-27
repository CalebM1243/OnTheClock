/** Where a player stands at his position before the season (#1967): the facts behind the
 * player view's chart, sentences and neighbors. Worked out from the list on the page when
 * his view opens, never for every row. */
import type { BoardPlayer } from "../core/api.gen";
import type { Pick } from "../core/pick-order";
import { roundPick } from "../core/round-pick";

/** How many players at his position the chart draws. */
export const CHART_PLAYERS = 36;

export interface Bar {
  readonly playerId: string;
  /** His height, 0 to 1 of the top player's. */
  readonly height: number;
  /** A new tier starts with him: a gap comes before his bar. */
  readonly newTier: boolean;
  readonly him: boolean;
}

export interface Standing {
  /** "Running backs by value". */
  readonly title: string;
  /** Empty when there is no chart: too few players, or he is past its end. */
  readonly bars: readonly Bar[];
  /** His place at the position, as the "Value rank" tile has it: "RB7". */
  readonly rank: string;
  readonly sentences: readonly string[];
  /** Up to two before him, him, and up to two after. */
  readonly near: readonly BoardPlayer[];
  readonly himId: string;
  /** "Usually goes at 3.04. Your nearest pick is 3.07."; "" with nothing to say. */
  readonly pick: string;
}

const TITLES: Readonly<Record<string, string>> = {
  QB: "Quarterbacks",
  RB: "Running backs",
  WR: "Wide receivers",
  TE: "Tight ends",
  K: "Kickers",
  DEF: "Defenses",
};

export interface Draft {
  readonly teams: number;
  /** An auction has no picks: the price tile says what he goes for. */
  readonly auction: boolean;
  /** The person's own picks; empty when their spot is not known. */
  readonly picks: readonly Pick[];
}

export function standingOf(
  player: BoardPlayer,
  players: readonly BoardPlayer[],
  draft: Draft,
): Standing {
  const position = players
    .filter((p) => p.position === player.position)
    .sort((a, b) => a.valueRank - b.valueRank);
  const at = position.findIndex((p) => p.playerId === player.playerId);
  return {
    title: `${TITLES[player.position ?? ""] ?? "Players"} by value`,
    bars: at < 0 ? [] : barsOf(position, at),
    rank: `${player.position ?? "No. "}${at + 1}`,
    sentences: at < 0 ? [] : sentencesOf(position, at),
    near: at < 0 ? [] : position.slice(Math.max(0, at - 2), at + 3),
    himId: player.playerId,
    pick: pickWords(player, draft),
  };
}

function barsOf(position: readonly BoardPlayer[], at: number): Bar[] {
  if (position.length < 3 || at >= CHART_PLAYERS) return [];
  const drawn = position.slice(0, CHART_PLAYERS);
  const top = Math.max(1, ...drawn.map((p) => p.value));
  // An injured player has no tier (0): he opens no gap, and the tier goes on after him.
  let tier = 0;
  return drawn.map((p, i) => {
    const newTier = p.positionTier > 0 && tier > 0 && p.positionTier !== tier;
    if (p.positionTier > 0) tier = p.positionTier;
    return {
      playerId: p.playerId,
      height: Math.max(0, p.value) / top,
      newTier,
      him: i === at,
    };
  });
}

/** How far apart two values are as written on the page, so the words agree with the rows. */
const apart = (a: BoardPlayer, b: BoardPlayer): number => Math.round(a.value) - Math.round(b.value);

/** Who is next and how far off, then what is left of his tier. An injured player is in no
 * tier, so he is neither "next" nor one of those left. */
function sentencesOf(position: readonly BoardPlayer[], at: number): string[] {
  const him = position[at] as BoardPlayer;
  const after = position.slice(at + 1).filter((p) => p.positionTier > 0);
  const next = after[0];
  const said: string[] = [];
  if (next !== undefined) {
    const less = apart(him, next);
    said.push(
      less < 1
        ? `Next: ${next.name}, the same value.`
        : `Next: ${next.name}, ${less} ${less === 1 ? "point" : "points"} of value less.`,
    );
  }
  if (him.positionTier < 1) return said;
  const more = after.filter((p) => p.positionTier === him.positionTier).length;
  if (more > 0) return [...said, `${more} more in his tier after him.`];
  const drop = next === undefined ? 0 : apart(him, next);
  const lower = drop < 1 ? "" : ` The next tier starts ${drop} lower.`;
  return [...said, `Last of tier ${him.positionTier}.${lower}`];
}

const pickName = (pick: Pick): string => `${pick.round}.${String(pick.roundPick).padStart(2, "0")}`;

function pickWords(player: BoardPlayer, draft: Draft): string {
  const { adp } = player;
  if (draft.auction || adp === null || adp < 1) return "";
  const usual = `Usually goes at ${roundPick(adp, draft.teams)}.`;
  const off = (pick: Pick): number => Math.abs(pick.pickNo - adp);
  const [first, ...rest] = draft.picks;
  if (first === undefined) return usual;
  const nearest = rest.reduce((best, pick) => (off(pick) < off(best) ? pick : best), first);
  return `${usual} Your nearest pick is ${pickName(nearest)}.`;
}
