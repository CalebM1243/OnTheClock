import { describe, expect, it } from "vitest";

import type { LineupPlayerOut } from "../src/core/api.gen";
import { seatStage, seatWhen } from "../src/league/seat-game";
import { setStarters, startersLine } from "../src/league/Starters";
import { lineupOf } from "./support/defender-lineup";

const defender = (over: Record<string, unknown>): LineupPlayerOut =>
  ({
    playerId: "9001",
    name: "Andrew Backer",
    position: "LB",
    team: "MIN",
    injury: null,
    projected: 0,
    low: 0,
    high: 0,
    unrated: true,
    ...over,
  }) as unknown as LineupPlayerOut;

describe("a defender's game", () => {
  it("says when he plays, then that he is playing, then how it ended", () => {
    const before = defender({ kickoff: "2026-12-27T18:00:00Z" });
    expect(seatStage(before)).toBe("before");
    expect(seatWhen(before, true)).toMatch(/\d:\d\d/);
    expect(seatWhen(defender({ scored: 0, locked: true }), true)).toBe("playing");
    expect(seatWhen(defender({ scored: 4, finished: true }), true)).toBe("final");
    const out = defender({ scored: 0, finished: true, injury: "Out" });
    expect(seatWhen(out, true)).toBe("didn't play");
  });

  it("says nothing of a game it doesn't know", () => {
    expect(seatWhen(defender({ team: null }), true)).toBe("");
  });

  it("leaves one on a bye out of what is still to come", () => {
    const off = defender({});
    const played = defender({ playerId: "9002", scored: 4, finished: true });
    const lineup = lineupOf(off);
    const both = {
      ...lineup,
      best: [...lineup.best, { slot: "DL", player: played }],
      holes: [{ slot: "LB", player: off, reason: "on a bye", fix: null }],
    };
    expect(startersLine(both, true)).toBe("1 done");
  });

  it("counts him, and marks one who can't play", () => {
    const hurt = defender({ injury: "Out", kickoff: "2026-12-27T18:00:00Z" });
    const lineup = lineupOf(hurt);
    expect(setStarters(lineup)).toEqual([{ player: hurt, change: true }]);
    expect(startersLine(lineup, true)).toMatch(/^1 to change/);
  });
});
