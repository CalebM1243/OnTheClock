/** Defenders we have no numbers for, on the Lineup pages (#1645). */
import { render } from "preact";
import { afterEach, describe, expect, it } from "vitest";

import type { LineupOut, LineupPlayerOut } from "../src/core/api.gen";
import { BestLineupTable } from "../src/league/BestLineup";
import { compareTwo } from "../src/league/compare";
import { faceScore, startersLine } from "../src/league/Starters";
import { isLower } from "../src/league/Versus";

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
  opponent: "vs DEN",
  kickoff: "2026-12-27T18:00:00Z",
  ...change,
});

/** As the server answers him: no position, no numbers, no game. */
const defender = (scored?: number): LineupPlayerOut => ({
  playerId: "dm",
  name: "Roquan Smith",
  position: null,
  team: "BAL",
  projected: 0,
  counted: null,
  injury: null,
  low: 0,
  high: 0,
  unrated: true,
  ...(scored === undefined ? {} : { scored, locked: true }),
});

const lineup = (...players: LineupPlayerOut[]): LineupOut =>
  ({
    best: players.map((player) => ({ slot: player.unrated ? "LB" : "WR", player })),
    changes: [],
    holes: [],
    pointsBest: 12,
    startersKnown: true,
  }) as unknown as LineupOut;

const host = document.createElement("div");
afterEach(() => render(null, host));

describe("an unrated defender", () => {
  it("is not counted as to come, and has no bye", () => {
    const played = man("Ann", { scored: 9, low: 9, high: 9 });
    expect(startersLine(lineup(played, man("Bo"), defender(4.7)), true)).toBe("1 done, 1 to come");
    expect(faceScore(defender(), true)).toMatchObject({ points: null, when: "not rated" });
    expect(faceScore(defender(4.7), true)).toMatchObject({ points: 4.7, scored: true, when: "" });
  });

  it("stands in the best lineup with his points, or as not rated", () => {
    render(<BestLineupTable lineup={lineup(man("Ann"), defender(4.7))} />, host);
    const row = () => host.querySelectorAll("tbody tr")[1]!.textContent;
    expect(row()).toContain("4.7");
    expect(row()).not.toMatch(/proj|bye|final/i);
    render(<BestLineupTable lineup={lineup(man("Ann"), defender())} />, host);
    expect(row()).toContain("not rated");
    expect(row()).not.toContain("0.0");
  });

  it("is never the lower figure before he has one", () => {
    expect(isLower(defender(), man("Ann"))).toBe(false);
    expect(isLower(defender(2), man("Ann", { scored: 9 }))).toBe(true);
  });

  it("compares without a made-up number", () => {
    const rows = compareTwo([defender(), man("Ann")], new Set(), { time: () => "Sun" }).rows;
    expect(rows.find((r) => r.label === "Projected")?.values[0]).toBe("Not rated");
    expect(rows.find((r) => r.label === "Usual range")?.values[0]).toBe("");
    expect(rows.find((r) => r.label === "Plays")?.values[0]).toBe("");
  });
});
