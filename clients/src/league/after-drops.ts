/** The pickups of a team over its roster limit, once the red card is done: a player the
 * card has already dropped, or moved to injured reserve or the taxi squad, can't make room
 * a second time. A move that counted on him says it needs one more open spot. */
import type { OverRosterOut, WaiverAdvice } from "../core/api.gen";

export const ONE_MORE_SPOT = "Needs one more open spot";

interface MakesRoom {
  readonly drop: { readonly playerId: string } | null;
  readonly toIr?: { readonly playerId: string } | null;
}

export function afterDrops(
  advice: WaiverAdvice,
  over: OverRosterOut | null | undefined,
): WaiverAdvice {
  if (!over) return advice;
  const used = new Set([...over.drop, ...over.ir, ...over.taxi].map((p) => p.playerId));
  const gone = (player: { readonly playerId: string } | null | undefined): boolean =>
    !!player && used.has(player.playerId);
  const free = <T extends MakesRoom>(row: T): T => ({
    ...row,
    drop: gone(row.drop) ? null : row.drop,
    ...("toIr" in row ? { toIr: gone(row.toIr) ? null : row.toIr } : {}),
  });
  return {
    ...advice,
    overRoster: over,
    moves: advice.moves.map(free),
    // Missing from an answer saved or served before these existed.
    trending: (advice.trending ?? []).map(free),
    // One who comes off injured reserve only to be dropped makes his own room.
    irReturns: (advice.irReturns ?? []).map((back) =>
      back.drop?.playerId === back.player.playerId ? back : free(back),
    ),
    streams: (advice.streams ?? []).map((s) => ({
      ...free(s),
      needsDrop: s.needsDrop || gone(s.drop),
    })),
  };
}
