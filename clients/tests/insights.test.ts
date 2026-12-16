import { describe, expect, it } from "vitest";

import type { TransactionCard } from "../src/core/api.gen";
import { initials, leaderboard, teamSeries } from "../src/league/insights";

const side = (team: number, gain: number, firstWeek: number | null, trail: number[]) => ({
  team,
  gets: ["P"],
  gives: [],
  gain,
  weeks: trail.length,
  firstWeek,
  getsPhotos: [],
  givesPhotos: [],
  trail,
});

const CARD: TransactionCard = {
  weeksGraded: 4,
  teamNames: {},
  readAt: null,
  teams: [
    { team: 1, trades: 10, waivers: 2, total: 12, moves: 2 },
    { team: 2, trades: -10, waivers: 0, total: -10, moves: 1 },
  ],
  moves: [
    {
      kind: "trade",
      week: 2,
      winner: 1,
      swing: 20,
      sides: [side(1, 10, 2, [4, 10]), side(2, -10, 2, [-3, -10])],
    },
    { kind: "waiver", week: 3, winner: null, swing: 2, sides: [side(1, 2, 3, [2])] },
  ],
};

describe("insights", () => {
  it("builds each team's running total, holding the last value", () => {
    const rows = teamSeries(CARD);
    expect(rows.find((r) => r.team === 1)?.values).toEqual([0, 4, 12, 12]);
    expect(rows.find((r) => r.team === 2)?.values).toEqual([0, -3, -10, -10]);
  });

  it("names the best and worst trader, best pickup and biggest trade", () => {
    const board = leaderboard(CARD);
    expect(board.bestTrader?.team).toBe(1);
    expect(board.worstTrader?.team).toBe(2);
    expect(board.bestPickup?.side.gain).toBe(2);
    expect(board.biggestTrade?.swing).toBe(20);
  });

  it("shows no trader tiles when nobody gained or lost", () => {
    const flat = { ...CARD, teams: CARD.teams.map((t) => ({ ...t, trades: 0 })) };
    const board = leaderboard(flat);
    expect(board.bestTrader).toBeNull();
    expect(board.worstTrader).toBeNull();
  });

  it("copes with a card from an older server (no trail)", () => {
    const old = JSON.parse(JSON.stringify(CARD)) as TransactionCard;
    for (const m of old.moves) for (const s of m.sides) delete (s as { trail?: unknown }).trail;
    expect(() => teamSeries(old)).not.toThrow();
  });

  it("makes initials", () => {
    expect(initials("Justin Jefferson")).toBe("JJ");
    expect(initials("Cal")).toBe("C");
    expect(initials("")).toBe("?");
  });
});
