/** Byes on the Board (issue #2105): shown when known, silent when not. */
import { describe, expect, it } from "vitest";

import { boardFacts } from "../src/board/facts";
import type { BoardOut, BoardPlayer } from "../src/core/api.gen";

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
});
