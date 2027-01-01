/** A team's games so far on Standings: the last-five letters and who is next. */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { LuckOut, RegretOut, WeekStory } from "../src/core/api.gen";
import { formWords, nextGames, seasonGames } from "../src/league/season-games";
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

const game = { firstName: "", secondName: "", firstRecord: null, secondRecord: null };
const STORY = {
  week: 2,
  finishedWeeks: [1, 2],
  games: [],
  table: [],
  awards: [],
  recap: { headline: "", chat: "", ai: "", games: [], watch: null },
  nextGames: [{ ...game, first: 1, second: 2 }],
} as unknown as WeekStory;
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

  it("names each team's next opponent from the newest recap", () => {
    expect(nextGames(STORY).get(1)).toEqual({ week: 3, opponent: 2 });
    expect(nextGames(STORY).get(2)).toEqual({ week: 3, opponent: 1 });
    expect(nextGames(null).size).toBe(0);
  });
});
