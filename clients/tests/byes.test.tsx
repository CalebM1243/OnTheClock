/** Byes on the Board and the cheat sheet (issue #2105): shown when known, silent when not. */
import { describe, expect, it } from "vitest";

import { boardFacts } from "../src/board/views";
import { keptHtml } from "../src/cheatsheet/kept-sheet";
import { rowsOf } from "../src/cheatsheet/sheet";
import type { BoardOut, BoardPlayer, ServedAdvice, SheetPlayer } from "../src/core/api.gen";

const player = (bye: number | null): BoardPlayer => ({
  playerId: "sleeper:1",
  name: "Jo Li",
  position: "RB",
  team: "KC",
  points: 200,
  value: 80,
  valueRank: 1,
  overallTier: 1,
  positionTier: 1,
  adp: 4,
  adpGap: 0,
  label: null,
  adpChange: null,
  injury: null,
  bye,
});

const facts = (bye: number | null) =>
  boardFacts(
    player(bye),
    { players: [player(bye)], teams: 12, adpDays: null } as unknown as BoardOut,
    () => 0,
  ).tiles;

describe("byes", () => {
  it("are a tile in the Board's player view, and absent before the schedule", () => {
    expect(facts(7).at(-1)).toEqual({ name: "Bye", value: "Week 7" });
    expect(facts(null).map((tile) => tile.name)).not.toContain("Bye");
  });

  const sheet = (bye: number | null): SheetPlayer => ({
    playerId: "1",
    name: "Jo Li",
    position: "RB",
    nflTeam: "KC",
    points: 200,
    value: 80,
    adp: 4,
    injury: null,
    price: null,
    bidUpTo: null,
    bye,
  });

  it("go with each row of the cheat sheet into the kept copy", () => {
    const served = { advice: { auction: null } } as ServedAdvice;
    const [row] = rowsOf(served, [sheet(9)]);
    expect(row?.bye).toBe(9);
    const html = keptHtml({
      title: "Made up",
      facts: [],
      made: "today",
      auction: false,
      groups: [],
      windows: [],
      placed: row ? [row] : [],
      notes: [],
      markOf: () => undefined,
    });
    expect(html).toContain("KC bye 9");
    expect(rowsOf(served, [sheet(null)])[0]?.bye).toBeNull();
  });
});
