import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { WhatIfOut } from "../src/core/api.gen";
import { WhatIf } from "../src/league/WhatIf";
import { hasApproximate, record, standings, tradeImpact } from "../src/league/whatif-standings";

afterEach(cleanup);

/** Three teams, two weeks. Team 1 beat team 2 in week 2 only because of a trade (+14 for
 * team 1, -14 for team 2 when undone flips it). Playoffs: top 1. */
const WHATIF: WhatIfOut = {
  teams: [1, 2, 3],
  regularWeeks: 14,
  playoffTeams: 1,
  trades: [
    {
      week: 1,
      sides: [
        { team: 1, gets: ["Star Back"], gives: ["Bad One"] },
        { team: 2, gets: ["Bad One"], gives: ["Star Back"] },
      ],
    },
  ],
  games: [
    { week: 1, home: 1, away: 3, homeScore: 100, awayScore: 90 },
    { week: 2, home: 1, away: 2, homeScore: 110, awayScore: 105 },
    { week: 2, home: 3, away: 2, homeScore: 80, awayScore: 70 },
  ],
  cells: [
    { team: 1, week: 2, trades: [0], effects: [0, -14], extraTrades: [], extraEffects: [] },
    { team: 2, week: 2, trades: [0], effects: [0, 14], extraTrades: [], extraEffects: [] },
  ],
};

describe("standings", () => {
  it("with every trade is the real record", () => {
    const rows = standings(WHATIF, new Set());
    expect(rows.map((r) => [r.team, record(r), r.rank, r.playoffs])).toEqual([
      [1, "2-0", 1, true],
      [3, "1-1", 2, false],
      [2, "0-2", 3, false],
    ]);
  });

  it("with the trade taken back replays the games", () => {
    const rows = standings(WHATIF, new Set([0]));
    // Week 2: team 1 110 - 14 = 96 against team 2 105 + 14 = 119: team 2 wins.
    // Week 2 team 3 80 vs team 2 84: team 2 wins.
    expect(rows.map((r) => [r.team, record(r), r.playoffs])).toEqual([
      [2, "2-0", true],
      [1, "1-1", false],
      [3, "0-2", false],
    ]);
  });

  it("counts ties and breaks equal records by points", () => {
    const tie: WhatIfOut = {
      ...WHATIF,
      games: [{ week: 1, home: 1, away: 2, homeScore: 50, awayScore: 50 }],
      cells: [],
    };
    const rows = standings(tie, new Set());
    expect(rows.slice(0, 2).map(record)).toEqual(["0-0-1", "0-0-1"]);
    expect(rows[2]?.team).toBe(3);
    const close: WhatIfOut = { ...tie, games: [], teams: [1, 2] };
    expect(standings(close, new Set()).map((r) => r.team)).toEqual([1, 2]);
  });

  it("uses the exact table for several trades in one team-week", () => {
    const two: WhatIfOut = {
      ...WHATIF,
      games: [{ week: 2, home: 1, away: 2, homeScore: 100, awayScore: 100 }],
      cells: [
        {
          team: 1,
          week: 2,
          trades: [0, 1],
          effects: [0, -12, -7, -23],
          extraTrades: [],
          extraEffects: [],
        },
      ],
    };
    const pf = (undone: number[]) =>
      standings(two, new Set(undone)).find((r) => r.team === 1)?.pointsFor;
    expect([pf([]), pf([0]), pf([1]), pf([0, 1])]).toEqual([100, 88, 93, 77]);
  });

  it("adds extra trades past the exact table one by one", () => {
    const many: WhatIfOut = {
      ...WHATIF,
      games: [{ week: 2, home: 1, away: 2, homeScore: 100, awayScore: 100 }],
      cells: [
        {
          team: 1,
          week: 2,
          trades: [0],
          effects: [0, -10],
          extraTrades: [5, 6],
          extraEffects: [-3, -4],
        },
      ],
    };
    const pf = (undone: number[]) =>
      standings(many, new Set(undone)).find((r) => r.team === 1)?.pointsFor;
    expect([pf([]), pf([6]), pf([0, 5]), pf([0, 5, 6])]).toEqual([100, 96, 87, 83]);
    expect(hasApproximate(many)).toBe(true);
    expect(hasApproximate(WHATIF)).toBe(false);
  });

  it("ignores teams a game names but the league lacks", () => {
    const odd: WhatIfOut = {
      ...WHATIF,
      games: [{ week: 1, home: 1, away: 99, homeScore: 1, awayScore: 2 }],
    };
    expect(standings(odd, new Set()).every((r) => r.wins === 0)).toBe(true);
  });
});

describe("what a trade changed", () => {
  it("lists wins gained and playoff spots moved", () => {
    const impact = tradeImpact(WHATIF, 0);
    expect(impact.changed).toEqual([
      { team: 1, wins: 1 },
      { team: 3, wins: 1 },
      { team: 2, wins: -2 },
    ]);
    expect(impact.playoffs).toEqual([
      { team: 1, madeIt: true },
      { team: 2, madeIt: false },
    ]);
  });

  it("is empty for a trade that changed nothing", () => {
    const none: WhatIfOut = { ...WHATIF, cells: [] };
    expect(tradeImpact(none, 0)).toEqual({ changed: [], playoffs: [] });
  });
});

describe("the what-if table", () => {
  const leader = (): string =>
    document.querySelector(".otl-teams > li .otl-team-name")?.textContent ?? "";

  it("toggles trades and shows the change against the real record", () => {
    render(<WhatIf whatif={WHATIF} names={{ "1": "Little Lambs" }} />);
    expect(leader()).toContain("Little Lambs");
    const box = screen.getByRole<HTMLInputElement>("checkbox");
    expect(box.checked).toBe(true);
    expect(screen.getAllByText(/Changed wins for/).length).toBe(1);
    fireEvent.click(box);
    expect(box.checked).toBe(false);
    expect(leader()).toContain("Team 2");
    expect(screen.getByText("In (was out)")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "All trades (real)" }));
    expect(leader()).toContain("Little Lambs");
    expect(screen.queryByText(/inferred from roster moves/)).toBeNull();
    expect(screen.getByText(/estimates rather than reproduces/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "No trades" }));
    expect(screen.getByRole<HTMLInputElement>("checkbox").checked).toBe(false);
  });
});
