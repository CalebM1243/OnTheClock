import { describe, expect, it } from "vitest";

import type { LineupPlayerOut, LineupSwapOut } from "../src/core/api.gen";
import { compare, type CompareOptions } from "../src/league/compare";

const OPTIONS: CompareOptions = { close: false, time: () => "Sun 12:00 PM" };

const man = (name: string, change: Partial<LineupPlayerOut> = {}): LineupPlayerOut => ({
  playerId: name,
  name,
  position: "WR",
  team: "KC",
  projected: 12,
  counted: null,
  injury: null,
  low: 4,
  high: 21,
  kickoff: "2026-12-27T18:00:00Z",
  ...change,
});

const swap = (change: Partial<LineupSwapOut> = {}): LineupSwapOut => ({
  start: man("Ann", { projected: 13.8 }),
  sit: man("Bo"),
  moves: [],
  pointsChange: 1.8,
  oddsChange: 0.02,
  ...change,
});

const rows = (s: LineupSwapOut, o = OPTIONS) =>
  Object.fromEntries(compare(s, o).rows.map((r) => [r.label, r.values]));

describe("comparing two players", () => {
  it("lists what the answer holds, and repeats nothing the row says", () => {
    expect(rows(swap())).toEqual({
      Projected: ["13.8 pts", "12.0 pts"],
      "Usual range": ["4 to 21 pts", "4 to 21 pts"],
      Kickoff: ["Sun 12:00 PM", "Sun 12:00 PM"],
    });
    expect(compare(swap(), OPTIONS).verdict).toBe("");
  });

  it("notes what a Questionable player is counted for, and why, under his number", () => {
    const s = swap({ sit: man("Bo", { counted: 9, injury: "Questionable" }) });
    const [first] = compare(s, OPTIONS).rows;
    expect(first?.values).toEqual(["13.8 pts", "9.0 pts"]);
    expect(first?.under).toEqual(["", "Questionable, 12.0 pts if he plays"]);
  });

  it("names rain", () => {
    const s = swap({ sit: man("Bo", { counted: 11, rain: true }) });
    expect(compare(s, OPTIONS).rows[0]?.under?.[1]).toBe("rain forecast, 12.0 pts if dry");
  });

  it("shows one player and no closing words for an empty spot", () => {
    for (const s of [swap({ sit: null }), swap({ start: null })]) {
      expect(compare(s, OPTIONS).players).toHaveLength(1);
      expect(compare(s, OPTIONS).verdict).toBe("");
    }
  });

  it("marks a locked player and one already playing or finished", () => {
    const s = swap({
      start: man("Ann", { locked: true, scored: 3.2, projected: 14 }),
      sit: man("Bo", { locked: true, scored: 12, low: 12, high: 12 }),
    });
    expect(rows(s).Projected).toEqual(["3.2 pts so far, 14.0 pts in all", "12.0 pts, final"]);
    expect(rows(s).Kickoff?.[0]).toBe("Sun 12:00 PM, locked");
    expect(rows(s)["Usual range"]?.[1]).toBe("");
  });

  it("says a close call is a toss-up only when the gap is small", () => {
    const close = { ...OPTIONS, close: true };
    expect(compare(swap({ pointsChange: -0.4 }), close).verdict).toBe(
      "This is nearly a toss-up. Go with whom you like.",
    );
    expect(compare(swap({ pointsChange: -2.6 }), close).verdict).toBe("");
  });
});
