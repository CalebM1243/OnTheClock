/** The Board page "In draft order": the same players by where they usually go, with the
 * person's own picks marked among them. */
import type { BoardPlayer } from "../core/api.gen";
import type { Pick } from "../core/pick-order";

/** The most rows in one block, so a phone can leave the ones off the screen unlaid. A
 * number two and three columns both divide. */
export const BLOCK = 12;

export interface OrderBlock {
  /** The person's picks that fall just before these players. */
  readonly picks: readonly Pick[];
  /** The first block of the players nobody has a usual pick for. */
  readonly unranked: boolean;
  readonly players: readonly BoardPlayer[];
}

/** A player's usual pick, or null when nobody drafts him. */
export function usualPick(player: BoardPlayer): number | null {
  return player.adp !== null && player.adp >= 1 ? player.adp : null;
}

/** The players with a usual pick, earliest first, then the rest as they came. A pick stands
 * before the first player whose usual pick is at or after it; picks with nobody between
 * them share a line, and a pick later than every player gets none. */
export function orderBlocks(
  players: readonly BoardPlayer[],
  mine: readonly Pick[],
): readonly OrderBlock[] {
  const ranked = players
    .flatMap((player) => {
      const at = usualPick(player);
      return at === null ? [] : [{ player, at }];
    })
    .sort((a, b) => a.at - b.at || a.player.valueRank - b.player.valueRank);
  const blocks: { picks: Pick[]; unranked: boolean; players: BoardPlayer[] }[] = [];
  let next = 0;
  for (const { player, at } of ranked) {
    const due: Pick[] = [];
    for (let pick = mine[next]; pick !== undefined && pick.pickNo <= at; pick = mine[++next])
      due.push(pick);
    let block = blocks[blocks.length - 1];
    if (block === undefined || due.length > 0 || block.players.length >= BLOCK) {
      block = { picks: due, unranked: false, players: [] };
      blocks.push(block);
    }
    block.players.push(player);
  }
  const rest = players.filter((player) => usualPick(player) === null);
  for (let i = 0; i < rest.length; i += BLOCK)
    blocks.push({ picks: [], unranked: i === 0, players: rest.slice(i, i + BLOCK) });
  return blocks;
}

/** "3.05" */
export function pickName(pick: Pick): string {
  return `${pick.round}.${String(pick.roundPick).padStart(2, "0")}`;
}
