/** A team's games so far on Standings: the last-five letters and the list under its row. */
import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { LuckOut, RegretOut } from "../src/core/api.gen";
import { formWords, seasonGames } from "../src/league/season-games";
import { StandingsPanel } from "../src/league/Standings";

afterEach(cleanup);

const week = (n: number, actual: number, opponent: number | null) => ({
  week: n,
  actual,
  best: actual,
  regret: 0,
  opponent,
  lostWin: false,
});
const side = (team: number, weeks: ReturnType<typeof week>[]) => ({
  team,
  regret: 0,
  actual: 0,
  best: 0,
  winsLost: 0,
  weeks,
});

const REGRET: RegretOut = {
  weeks: 2,
  opponentsKnown: true,
  blunders: [],
  teams: [
    // Listed newest first on purpose: the games come out oldest first.
    side(1, [week(2, 90, 2), week(1, 120.25, 2)]),
    side(2, [week(1, 100, 1), week(2, 90, 1)]),
    // A bye week, and a week whose opponent has no score, are left out.
    side(3, [week(1, 80, null), week(2, 70, 9)]),
  ],
};

const luckTeam = (id: number, wins: number, losses: number) => ({
  team: id,
  wins,
  losses,
  ties: 0,
  allPlayWins: 0,
  allPlayLosses: 0,
  allPlayTies: 0,
  expectedWins: wins,
  luck: 0,
  pointsFor: 200 + id,
  pointsAgainst: 190,
  byWeek: [],
});
const LUCK: LuckOut = { weeks: [1, 2], teams: [luckTeam(1, 1, 0), luckTeam(2, 0, 1)] };
const label = (id: number): string => `Team ${id}`;

describe("a team's games so far", () => {
  it("pairs each week's score with the opponent's, oldest first", () => {
    const games = seasonGames(REGRET);
    expect(games.get(1)).toEqual([
      { week: 1, points: 120.25, opponent: 2, against: 100, result: "W" },
      { week: 2, points: 90, opponent: 2, against: 90, result: "T" },
    ]);
    expect(games.get(2)?.map((game) => game.result)).toEqual(["L", "T"]);
    expect(games.get(3)).toEqual([]);
  });

  it("has none when the opponents are not known, or there is no card", () => {
    expect(seasonGames({ ...REGRET, opponentsKnown: false }).size).toBe(0);
    expect(seasonGames(null).size).toBe(0);
    expect(seasonGames(undefined).size).toBe(0);
  });

  it("says the results in words", () => {
    const games = seasonGames(REGRET).get(1) ?? [];
    expect(formWords(games)).toBe("Last 2 games: won, tied");
    expect(formWords(games.slice(0, 1))).toBe("Last game: won");
  });

  it("shows the last five as letters on each row, read out as words", () => {
    render(<StandingsPanel luck={LUCK} label={label} regret={REGRET} />);
    const form = screen.getByRole("img", { name: "Last 2 games: won, tied" });
    expect(form.textContent).toBe("WT");
    expect(screen.getByRole("img", { name: "Last 2 games: lost, tied" })).toBeTruthy();
    expect(screen.getByText(/letters are its last five results/)).toBeTruthy();
  });

  it("shows no letters without the card's games", () => {
    render(<StandingsPanel luck={LUCK} label={label} />);
    expect(screen.queryByRole("img")).toBeNull();
    expect(screen.queryByText(/last five results/)).toBeNull();
  });

  it("lists the games under an opened row, above the players", () => {
    const fetch = vi.fn(() => new Promise<Response>(() => {}));
    const asking = {
      fetch,
      serverUrl: "https://example.test",
      token: "t",
      platform: "sleeper" as const,
      leagueId: "77",
      username: "me",
    };
    render(<StandingsPanel luck={LUCK} label={label} regret={REGRET} asking={asking} />);
    expect(screen.queryByRole("list", { name: "Team 1's games" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Team 1/ }));
    const rows = within(screen.getByRole("list", { name: "Team 1's games" }))
      .getAllByRole("listitem")
      .map((li) => li.textContent.replace(/\s+/g, " ").trim());
    expect(rows).toEqual(["Week 1Beat Team 2120.3– to 100.0", "Week 2Tied Team 290.0– to 90.0"]);
    expect(screen.getByText(/games and players/)).toBeTruthy();
  });
});
