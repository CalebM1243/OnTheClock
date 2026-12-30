/** The list as it first opens: a copy of the suggested claims, which are left as they are. */
import type { WaiverAdvice, WaiverPlayer } from "../core/api.gen";
import { MOST_LINES, type ClaimLine } from "./claims-model";

export function lineFor(
  player: Pick<WaiverPlayer, "playerId" | "name" | "position" | "team">,
  bid: number | null,
  drop: Pick<WaiverPlayer, "playerId" | "name"> | null = null,
): ClaimLine {
  return {
    id: player.playerId,
    name: player.name,
    position: player.position,
    team: player.team,
    bid,
    drop: drop === null ? null : { id: drop.playerId, name: drop.name },
    after: null,
  };
}

/** The moves that are claims, in their order: one that can be made now needs none. */
export function suggestedLines(advice: WaiverAdvice): readonly ClaimLine[] {
  const claims = advice.moves.filter((m) => m.addable !== "now" && m.addable !== "no");
  const seen = new Set<string>();
  return claims
    .filter((m) => !seen.has(m.add.playerId) && seen.add(m.add.playerId))
    .slice(0, MOST_LINES)
    .map((m) => lineFor(m.add, m.bid, m.drop));
}
