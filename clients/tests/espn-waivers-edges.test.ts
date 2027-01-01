/** Edges of the waiver snapshot read from an ESPN league (`core/espn-waivers.ts`). */
import { describe, expect, it } from "vitest";

import { waiverSnapshot } from "../src/core/espn-waivers";

const entry = (id: number) => ({
  lineupSlotId: 20,
  playerPoolEntry: { player: { id, fullName: `Made Up ${id}`, defaultPositionId: 2 } },
});

describe("ESPN waivers' edges", () => {
  it.each([
    ["is nothing at all", null],
    ["has no player", { lineupSlotId: 20 }],
  ])("keeps the rest of a roster after an entry that %s", (_, bad) => {
    const league = {
      scoringPeriodId: 3,
      settings: {},
      teams: [{ id: 3, roster: { entries: [bad, entry(900001)] } }],
    };
    const made = waiverSnapshot(league, null, 3, 2026);
    if (!("snapshot" in made)) throw new Error(made.problem);
    expect(made.snapshot.teams[0]?.players).toEqual([900001]);
  });
});
