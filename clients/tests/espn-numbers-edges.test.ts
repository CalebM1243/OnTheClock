/** Edges of the numbers and past seasons read for a draft (`core/espn.ts`). */
import { describe, expect, it } from "vitest";

import { pastSeasons, rankingsFrom } from "../src/core/espn";

describe("ESPN draft reading's edges", () => {
  it("leaves out an average draft position of 0", () => {
    const player = {
      id: 900001,
      draftRanksByRankType: { PPR: { rank: 1 } },
      ownership: { averageDraftPosition: 0 },
    };
    expect(rankingsFrom({ players: [{ player }] }).get(900001)).not.toHaveProperty("adp");
  });

  it("reads back as far as the season 2000 and no further", () => {
    const league = { status: { previousSeasons: [1999, 2000] } };
    expect(pastSeasons(league, "2002")).toEqual(["2000"]);
  });
});
