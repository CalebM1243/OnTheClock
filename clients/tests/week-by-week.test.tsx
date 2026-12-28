/** Week by week (issue #2305): the table after each week, and the page that shows it. */
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { LuckOut, LuckTeamOut, RegretOut } from "../src/core/api.gen";
import { takeAskedWeek } from "../src/league/asked-week";
import { standingsOrder } from "../src/league/live-standings";
import { finding, places, season } from "../src/league/week-by-week";
import { WeekByWeek } from "../src/league/WeekByWeek";

afterEach(() => {
  cleanup();
  takeAskedWeek();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

/** Scores by week for four teams; 1 plays 2 and 3 plays 4, then 1-3 and 2-4, then 1-4, 2-3. */
const SCORES = [
  [100, 90, 80, 70],
  [110, 95, 120, 60],
  [50, 130, 90, 85],
];
const PAIRS = [
  [
    [1, 2],
    [3, 4],
  ],
  [
    [1, 3],
    [2, 4],
  ],
  [
    [1, 4],
    [2, 3],
  ],
];

const opponent = (team: number, week: number): number => {
  const pair = PAIRS[week]?.find((p) => p.includes(team)) as number[];
  return pair.find((t) => t !== team) as number;
};

function regret(weeks = 3): RegretOut {
  return {
    opponentsKnown: true,
    blunders: [],
    weeks,
    teams: [1, 2, 3, 4].map((team) => ({
      team,
      actual: 0,
      best: 0,
      regret: 0,
      winsLost: 0,
      weeks: SCORES.slice(0, weeks).map((scores, at) => ({
        week: at + 1,
        actual: scores[team - 1] as number,
        best: 0,
        regret: 0,
        lostWin: false,
        opponent: opponent(team, at),
      })),
    })),
  };
}

function team(id: number, wins: number, losses: number, pointsFor: number): LuckTeamOut {
  return {
    team: id,
    wins,
    losses,
    ties: 0,
    allPlayWins: 0,
    allPlayLosses: 0,
    allPlayTies: 0,
    expectedWins: 0,
    luck: 0,
    pointsFor,
    pointsAgainst: 0,
    byWeek: [],
  };
}

// Worked out by hand. Week 1: 1 and 3 win. Week 2: 3 beats 1, 2 beats 4. Week 3: 4 beats 1,
// 2 beats 3.
const LUCK: LuckOut = {
  weeks: [1, 2, 3],
  teams: [team(1, 1, 2, 260), team(2, 2, 1, 315), team(3, 2, 1, 290), team(4, 1, 2, 215)],
};

const label = (n: number): string => `Team ${n}`;
const orders = (made: ReturnType<typeof season>) => made.tables.map((t) => t.map((x) => x.team));

describe("the table after each week", () => {
  it("is by wins, then points for, a tie on wins going to the higher scorer", () => {
    expect(orders(season(LUCK, regret()))).toEqual([
      [1, 3, 2, 4],
      [3, 1, 2, 4],
      [2, 3, 1, 4],
    ]);
  });

  it("ends as Standings has it", () => {
    const made = season(LUCK, regret());
    expect(made.tables.at(-1)).toEqual(standingsOrder(LUCK.teams));
    expect(places(made.tables, 1)).toEqual([1, 2, 3]);
  });

  it("counts the result against the median in a median league", () => {
    // Week 1's median is 85: 1 and 2 beat it, 3 and 4 do not.
    const fixed: LuckOut = {
      weeks: [1],
      medianGame: true,
      teams: [team(1, 2, 0, 100), team(2, 1, 1, 90), team(3, 1, 1, 80), team(4, 0, 2, 70)],
    };
    expect(orders(season(fixed, regret(1)))).toEqual([[1, 2, 3, 4]]);
  });

  it("is left out where the record can't be rebuilt", () => {
    const other = { ...LUCK, teams: LUCK.teams.map((t) => ({ ...t, wins: t.wins + 1 })) };
    expect(season(other, regret()).tables).toEqual([]);
    expect(season({ ...LUCK, standingsDiffer: true }, regret()).tables).toEqual([]);
  });

  it("says when you led, or your best place", () => {
    const made = season(LUCK, regret());
    const nth = (n: number): string => `${n}.`;
    expect(finding(made, 1, nth)).toBe("You led the league after 1 of 3 weeks.");
    expect(finding(made, 4, nth)).toBe("Your best place: 4., after week 1.");
    expect(finding(made, null, nth)).toBeNull();
  });
});

function draw(luck: LuckOut = LUCK, weeks = 3) {
  const open = vi.fn();
  render(<WeekByWeek luck={luck} regret={regret(weeks)} label={label} mine={3} onOpenTab={open} />);
  return open;
}

const raced = (): string[] =>
  within(screen.getByRole("region", { name: /The race/ }))
    .getAllByRole("listitem")
    .map((row) => row.querySelector(".otl-wbw-name")?.textContent ?? "");

describe("the Week by week page", () => {
  it("opens on the last week, steps back and plays forward", () => {
    vi.useFakeTimers();
    draw();
    expect(raced()).toEqual(["Team 2", "Team 3", "Team 1", "Team 4"]);
    fireEvent.click(screen.getByRole("button", { name: "Back" }));
    expect(raced()[0]).toBe("Team 3");
    fireEvent.input(screen.getByRole("slider", { name: "Week" }), { target: { value: "0" } });
    expect(raced()[0]).toBe("Team 1");
    fireEvent.click(screen.getByRole("button", { name: "Play" }));
    void act(() => void vi.advanceTimersByTime(20_000));
    expect(raced()[0]).toBe("Team 2");
    expect(screen.getByRole("button", { name: "Play" })).toBeTruthy();
  });

  it("has no Play button where less motion is wanted", () => {
    vi.stubGlobal("matchMedia", () => ({ matches: true }));
    draw();
    expect(screen.queryByRole("button", { name: "Play" })).toBeNull();
    expect(screen.getByRole("slider", { name: "Week" })).toBeTruthy();
  });

  it("puts your row first in the grid and opens a week's recap from a score", () => {
    const open = draw();
    const rows = within(screen.getByRole("table")).getAllByRole("rowheader");
    expect(rows[0]?.textContent).toBe("Team 3");
    fireEvent.click(screen.getAllByRole("button", { name: /week 2 recap/ })[0] as HTMLElement);
    expect(open).toHaveBeenCalledWith("week-recap");
    expect(takeAskedWeek()).toBe(2);
  });

  it("shows only the grid after one week, and where the record can't be rebuilt", () => {
    draw(
      {
        weeks: [1],
        teams: [team(1, 1, 0, 100), team(2, 0, 1, 90), team(3, 1, 0, 80), team(4, 0, 1, 70)],
      },
      1,
    );
    expect(screen.queryByRole("region", { name: /The race/ })).toBeNull();
    expect(screen.getByRole("table")).toBeTruthy();
    cleanup();
    draw({ ...LUCK, teams: LUCK.teams.map((t) => ({ ...t, wins: t.wins + 1 })) });
    expect(screen.getByText(/don't add up/)).toBeTruthy();
    cleanup();
    draw({ ...LUCK, standingsDiffer: true });
    expect(screen.queryByRole("region", { name: /The race/ })).toBeNull();
    expect(screen.getByText(/don't match its weekly scores/)).toBeTruthy();
  });
});
