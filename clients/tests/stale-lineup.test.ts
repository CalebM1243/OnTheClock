import { describe, expect, it } from "vitest";

import type { LineupOut, LineupPlayerOut, LineupSwapOut } from "../src/core/api.gen";
import { keptLineupText, stillGood, unreachedWords } from "../src/league/stale-lineup";

const SUNDAY_NOON = Date.parse("2026-12-20T17:00:00Z");
const HOUR = 3_600_000;

const man = (name: string, kickoff: number): LineupPlayerOut => ({
  playerId: name,
  name,
  position: "WR",
  team: "KC",
  projected: 10,
  counted: null,
  injury: null,
  low: 4,
  high: 16,
  kickoff: new Date(kickoff).toISOString(),
});

const swap = (kickoff: number): LineupSwapOut => ({
  start: man("a", kickoff),
  sit: man("b", SUNDAY_NOON + 8 * HOUR),
  moves: [],
  pointsChange: 1,
  oddsChange: null,
});

const lineup = {
  changes: [swap(SUNDAY_NOON), swap(SUNDAY_NOON + 4 * HOUR)],
  closeCalls: [swap(SUNDAY_NOON)],
  holes: [{ slot: "WR", player: null, fix: swap(SUNDAY_NOON) }],
  upside: { kind: "safer", swap: swap(SUNDAY_NOON) },
  rainPending: true,
} as unknown as LineupOut;

describe("a kept lineup", () => {
  it("hides every change whose game has started since", () => {
    const shown = stillGood(lineup, SUNDAY_NOON - HOUR, SUNDAY_NOON + HOUR);
    expect(shown?.changes).toHaveLength(1);
    expect(shown?.closeCalls).toEqual([]);
    expect(shown?.holes[0]?.fix).toBeNull();
    expect(shown?.upside).toBeNull();
    expect(shown?.rainPending).toBe(false);
  });

  it("is not shown in the next week", () => {
    const monday = Date.parse("2026-12-21T20:00:00Z");
    expect(stillGood(lineup, monday, monday + HOUR)).not.toBeNull();
    expect(stillGood(lineup, monday, Date.parse("2026-12-22T09:00:00Z"))).toBeNull();
  });

  it("names Sleeper only when the server says it was Sleeper", () => {
    expect(unreachedWords(503, "Sleeper is unavailable")).toBe("We can't reach Sleeper right now.");
    expect(unreachedWords(503, "The advice took too long")).toBe(
      "We can't get a new check right now.",
    );
    expect(unreachedWords(null, null)).toBe("We can't connect right now.");
  });

  it("says when it is from, with the day when that isn't today", () => {
    const at = new Date(2026, 11, 20, 10, 42).getTime();
    expect(keptLineupText("Why.", at, at + HOUR)).toBe(
      "Why. This is your lineup check from 10:42 AM. Injuries since then are not in it.",
    );
    expect(keptLineupText("Why.", at, at + 20 * HOUR)).toContain("from Sun 10:42 AM.");
  });
});
