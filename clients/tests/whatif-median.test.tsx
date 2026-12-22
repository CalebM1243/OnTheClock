import { cleanup, render } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { LuckOut, WhatIfOut } from "../src/core/api.gen";
import { LuckPanel } from "../src/league/Luck";
import { WhatIf } from "../src/league/WhatIf";
import { MEDIAN_NOTE, record, standings } from "../src/league/whatif-standings";

afterEach(cleanup);

/** One week, two games: 1 beats 2 and 3 beats 4. Median 100. */
const WHATIF: WhatIfOut = {
  teams: [1, 2, 3, 4],
  regularWeeks: 14,
  playoffTeams: 2,
  trades: [
    {
      week: 1,
      sides: [
        { team: 1, gets: ["A"], gives: ["B"] },
        { team: 4, gets: ["B"], gives: ["A"] },
      ],
    },
  ],
  games: [
    { week: 1, home: 1, away: 2, homeScore: 120, awayScore: 110 },
    { week: 1, home: 3, away: 4, homeScore: 90, awayScore: 80 },
  ],
  cells: [
    { team: 1, week: 1, trades: [0], effects: [0, -35], extraTrades: [], extraEffects: [] },
    { team: 4, week: 1, trades: [0], effects: [0, 35], extraTrades: [], extraEffects: [] },
  ],
  median: { weeks: [1], byes: [] },
};

const rows = (whatif: WhatIfOut, undone: number[] = []): Record<number, string> =>
  Object.fromEntries(standings(whatif, new Set(undone)).map((s) => [s.team, record(s)]));

describe("the weekly median game", () => {
  it("adds a second result for every team", () => {
    expect(rows(WHATIF)).toEqual({ 1: "2-0", 2: "1-1", 3: "1-1", 4: "0-2" });
  });

  it("moves with the changed scores, flipping a third team's result", () => {
    // Undone: 85, 110, 90, 115 (median 100): teams 2 and 4 now win both.
    expect(rows(WHATIF, [0])).toEqual({ 1: "0-2", 2: "2-0", 3: "0-2", 4: "2-0" });
    const third: WhatIfOut = {
      ...WHATIF,
      games: [
        { week: 1, home: 1, away: 2, homeScore: 120, awayScore: 101 },
        { week: 1, home: 3, away: 4, homeScore: 99, awayScore: 80 },
      ],
      cells: [
        { team: 1, week: 1, trades: [0], effects: [0, -35], extraTrades: [], extraEffects: [] },
      ],
    };
    expect(rows(third)[3]).toBe("1-1"); // median 100: 99 is below it
    expect(rows(third, [0])[3]).toBe("2-0"); // median 92: now above it
  });

  it("is half a win for a score equal to the median, with byes counted", () => {
    const odd: WhatIfOut = {
      ...WHATIF,
      teams: [1, 2, 3],
      games: [{ week: 1, home: 1, away: 2, homeScore: 120, awayScore: 100.01 }],
      cells: [],
      median: { weeks: [1], byes: [{ week: 1, team: 3, score: 80 }] },
    };
    expect(rows(odd)).toEqual({ 1: "2-0", 2: "0-1-1", 3: "0-1" });
  });

  it("is not played in weeks the server leaves out, or without the setting", () => {
    const h2h = { 1: "1-0", 2: "0-1", 3: "1-0", 4: "0-1" };
    expect(rows({ ...WHATIF, median: { weeks: [], byes: [] } })).toEqual(h2h);
    const { median: _median, ...without } = WHATIF;
    expect(rows(without)).toEqual(h2h);
  });

  it("is said on the page only where it applies", () => {
    expect(render(<WhatIf whatif={WHATIF} />).container.textContent).toContain(MEDIAN_NOTE);
    cleanup();
    const { median: _median, ...without } = WHATIF;
    expect(render(<WhatIf whatif={without} />).container.textContent).not.toContain(MEDIAN_NOTE);
    cleanup();
    const team = {
      team: 1,
      wins: 2,
      losses: 0,
      ties: 0,
      allPlayWins: 3,
      allPlayLosses: 0,
      allPlayTies: 0,
      expectedWins: 2,
      luck: 0,
      pointsFor: 120,
      pointsAgainst: 110,
      byWeek: [0],
    };
    const luck: LuckOut = { weeks: [1], teams: [team], medianGame: true };
    const label = (n: number): string => `Team ${n}`;
    const on = render(<LuckPanel luck={luck} label={label} />);
    expect(on.container.textContent).toContain(MEDIAN_NOTE);
    cleanup();
    const off = render(<LuckPanel luck={{ weeks: [1], teams: [team] }} label={label} />);
    expect(off.container.textContent).not.toContain(MEDIAN_NOTE);
  });
});
