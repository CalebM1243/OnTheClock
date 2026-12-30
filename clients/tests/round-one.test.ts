/** Who picks where in round 1 (#3152). */
import { describe, expect, it } from "vitest";

import { spots } from "../src/league/RoundOne";

type Report = Parameters<typeof spots>[0];

describe("a name for each spot", () => {
  it("puts the person at their own spot and leaves unknown ones unnamed", () => {
    const report = {
      leaguemates: [
        { teamSlot: 1, teamName: "Gophers" },
        { teamSlot: null, teamName: "Night Owls" },
      ],
    } as unknown as Report;
    expect(spots(report, 3, 2)).toEqual(["Gophers", "You", null]);
  });
});
