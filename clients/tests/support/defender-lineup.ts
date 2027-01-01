import type { LineupOut, LineupPlayerOut } from "../../src/core/api.gen";

/** A lineup of one defender spot, filled by a player who can't play. */
export const lineupOf = (player: LineupPlayerOut): LineupOut =>
  ({
    best: [{ slot: "LB", player }],
    holes: [{ slot: "LB", player, reason: "Out", fix: null }],
    changes: [],
    startersKnown: true,
    pointsBest: 0,
  }) as unknown as LineupOut;
