/** What the extension must send about an ESPN league's standings rules. */
import { describe, expect, it } from "vitest";

import { historySnapshot } from "../src/core/espn-history";

const teams = [{ id: 1, players: [1], starters: [1], points: { "1": 5 } }];

const league = (scoring: object) => ({
  settings: {
    rosterSettings: { lineupSlotCounts: { "2": 1 } },
    scheduleSettings: { matchupPeriodCount: 14, playoffTeamCount: 4 },
    scoringSettings: scoring,
  },
  teams: [
    { id: 1, name: "One", divisionId: 0 },
    { id: 2, name: "Two", divisionId: 1 },
  ],
});

const sent = (scoring: object) => {
  const made = historySnapshot(2026, league(scoring), [{ period: 1, teams }], [], new Map());
  if (!("snapshot" in made)) throw new Error(made.problem);
  return made.snapshot;
};

describe("an ESPN league's standings rules", () => {
  it("says that the top half of each week gets an extra win", () => {
    expect(sent({ scoringEnhancementType: "WIN_BONUS_TOP_HALF" })).toMatchObject({
      medianGame: true,
    });
    expect("medianGame" in sent({ scoringEnhancementType: "NONE" })).toBe(false);
  });

  it("sends each team's division", () => {
    expect(sent({}).teams).toEqual([
      { id: 1, name: "One", division: 0 },
      { id: 2, name: "Two", division: 1 },
    ]);
  });
});

describe("an ESPN league's matchup calendar", () => {
  const sentFor = (matchupPeriods: object) => {
    const made = historySnapshot(
      2026,
      { ...league({}), settings: { ...league({}).settings, scheduleSettings: { matchupPeriods } } },
      [{ period: 1, teams }],
      [],
      new Map(),
    );
    if (!("snapshot" in made)) throw new Error(made.problem);
    return made.snapshot;
  };

  it("is sent when a matchup lasts more than a week", () => {
    expect(sentFor({ "1": [1, 2], "2": [3, 4] }).matchupWeeks).toEqual({
      "1": [1, 2],
      "2": [3, 4],
    });
  });

  it.each([
    ["every matchup is one week", { "1": [1], "2": [2] }],
    ["a week is in two", { "1": [1, 2], "2": [2, 3] }],
    ["a week is past the season", { "1": [1, 19] }],
    ["a matchup has no week", { "1": [] }],
    ["there is none", {}],
  ])("is left out when %s", (_, periods) => {
    expect("matchupWeeks" in sentFor(periods)).toBe(false);
  });
});
