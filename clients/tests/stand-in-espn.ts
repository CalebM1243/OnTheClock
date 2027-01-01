/** A made-up ESPN with one made-up team, for the tests of changing a lineup (issue #2010).
 * It keeps ESPN's own rules: all moves of a request or none, no spot over its count, nobody
 * whose game has started, only spots a player may fill. */
import type { OrderOut } from "../src/core/api.gen";

export const LEAGUE_ID = "1249989";
export const ORDER_ID = "abcdefghijklmnopqrstuvwxyz012345";
export const OWNER = "{0A1B2C3D-0000-4000-8000-ABCDEFABCDEF}";

interface Man {
  slot: number;
  eligible: number[];
  locked?: boolean;
}

/** QB, two RB, two WR, TE, two flex (23), K, D/ST, bench, IR. */
const COUNTS = { 0: 1, 2: 2, 4: 2, 6: 1, 16: 1, 17: 1, 20: 7, 21: 1, 23: 2 };
const RB = [2, 23, 20, 21];
const WR = [4, 23, 20, 21];

export const TEAM = (): Record<number, Man> => ({
  1: { slot: 0, eligible: [0, 20, 21] },
  2: { slot: 2, eligible: RB },
  3: { slot: 2, eligible: RB },
  4: { slot: 4, eligible: WR },
  5: { slot: 4, eligible: WR },
  6: { slot: 6, eligible: [6, 23, 20, 21] },
  7: { slot: 23, eligible: RB },
  8: { slot: 23, eligible: WR },
  9: { slot: 17, eligible: [17, 20, 21] },
  [-16012]: { slot: 16, eligible: [16, 20] },
  10: { slot: 20, eligible: [0, 20, 21] },
  11: { slot: 20, eligible: RB },
  12: { slot: 20, eligible: WR },
  13: { slot: 20, eligible: [6, 23, 20, 21] },
  14: { slot: 20, eligible: [17, 20, 21] },
  [-16002]: { slot: 20, eligible: [16, 20] },
  15: { slot: 21, eligible: RB },
});

interface Request {
  readonly url: string;
  readonly body: {
    teamId: number;
    scoringPeriodId: number;
    items: { playerId: number; type: string; fromLineupSlotId: number; toLineupSlotId: number }[];
  };
}

export class StandInEspn {
  team = TEAM();
  week = 14;
  teamId = 3;
  owners = [OWNER];
  counts: Record<number, number> = { ...COUNTS };
  /** Every change asked for. */
  readonly requests: Request[] = [];
  reads = 0;
  signedOut = false;
  down = false;
  /** What becomes of a change: made; made with no answer; made for half; refused. */
  mode: "good" | "silent" | "half" | "refuse" | "signed-out" | "broken" = "good";

  league(): Record<string, unknown> {
    return {
      id: Number(LEAGUE_ID),
      seasonId: 2026,
      scoringPeriodId: this.week,
      status: { latestScoringPeriod: this.week },
      settings: { rosterSettings: { lineupSlotCounts: this.counts } },
      teams: [
        {
          id: this.teamId,
          owners: this.owners,
          roster: {
            entries: Object.entries(this.team).map(([id, man]) => ({
              lineupSlotId: man.slot,
              playerPoolEntry: {
                lineupLocked: man.locked === true,
                player: { id: Number(id), eligibleSlots: man.eligible },
              },
            })),
          },
        },
        { id: 5, owners: ["{99999999-0000-4000-8000-ABCDEFABCDEF}"], roster: { entries: [] } },
      ],
    };
  }

  read = (): Promise<{ status: number; json(): Promise<unknown> }> => {
    this.reads += 1;
    if (this.down) return Promise.reject(new TypeError("Failed to fetch"));
    const status = this.signedOut ? 401 : 200;
    return Promise.resolve({ status, json: () => Promise.resolve(this.league()) });
  };

  private fault(items: Request["body"]["items"]): string | null {
    const after = new Map(Object.entries(this.team).map(([id, m]) => [Number(id), m.slot]));
    for (const item of items) {
      const man = this.team[item.playerId];
      if (man === undefined || man.slot !== item.fromLineupSlotId) return "TRAN_ROSTER_SAME_SLOT";
      if (man.locked === true) return "TRAN_LINEUP_LOCKED";
      if (!man.eligible.includes(item.toLineupSlotId)) return "TRAN_ROSTER_SLOT_LIMIT_EXCEEDED";
      after.set(item.playerId, item.toLineupSlotId);
    }
    const over = [...new Set(after.values())].some(
      (slot) => [...after.values()].filter((s) => s === slot).length > (this.counts[slot] ?? 0),
    );
    return over ? "TRAN_ROSTER_SLOT_LIMIT_EXCEEDED" : null;
  }

  write = (
    url: string,
    init: { readonly body: string },
  ): Promise<{ status: number; json(): Promise<unknown> }> => {
    const body = JSON.parse(init.body) as Request["body"];
    this.requests.push({ url, body });
    const answer = (status: number, type?: string) =>
      Promise.resolve({
        status,
        json: () => Promise.resolve(type === undefined ? {} : { details: [{ type }] }),
      });
    if (this.mode === "signed-out") return answer(401, "AUTH_MISSING_CREDENTIALS");
    if (this.mode === "refuse") return answer(409, "TRAN_SOMETHING_NEW");
    const fault = this.fault(body.items);
    if (fault !== null) return answer(409, fault);
    const made = this.mode === "half" ? body.items.slice(0, 1) : body.items;
    if (this.mode !== "broken")
      for (const item of made) (this.team[item.playerId] as Man).slot = item.toLineupSlotId;
    if (this.mode === "broken") return answer(503);
    return this.mode === "silent"
      ? Promise.reject(new DOMException("too late", "AbortError"))
      : answer(200);
  };

  /** Moves as the server would keep them, from the team as it is now. */
  order(moves: Record<number, number>, over: Partial<OrderOut> = {}): OrderOut {
    return {
      id: ORDER_ID,
      leagueId: LEAGUE_ID,
      season: 2026,
      week: 14,
      teamId: 3,
      secondsLeft: null,
      taken: false,
      moves: Object.entries(moves).map(([id, toSlot]) => ({
        playerId: Number(id),
        name: `Player ${id}`,
        fromSlot: this.team[Number(id)]?.slot ?? 20,
        toSlot,
        spot: "FLEX",
      })),
      before: Object.entries(this.team).map(([id, m]) => ({ playerId: Number(id), slot: m.slot })),
      state: "waiting",
      reason: null,
      undoes: null,
      ...over,
    };
  }
}
