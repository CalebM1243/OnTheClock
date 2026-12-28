import { cleanup, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { RegretOut, RegretTeamOut } from "../src/core/api.gen";
import { RegretPanel } from "../src/league/Regret";
import { costWords, standingWords } from "../src/league/RegretYours";

afterEach(cleanup);

function team(id: number, regret: number, lost: readonly number[] = []): RegretTeamOut {
  return {
    team: id,
    regret,
    actual: 200,
    best: 200 + regret,
    winsLost: lost.length,
    weeks: [1, 2].map((week) => ({
      week,
      actual: 100,
      best: 100 + regret / 2,
      regret: regret / 2,
      lostWin: lost.includes(week),
      opponent: null,
    })),
  };
}

const BLUNDER = { team: 1, week: 1, regret: 30, lostWin: true, benched: [], started: [] };

const REGRET: RegretOut = {
  weeks: 2,
  opponentsKnown: true,
  teams: [team(1, 60, [2, 1]), team(2, 40), team(3, 20)],
  blunders: [BLUNDER],
};

const show = (mine: number | undefined, regret: RegretOut = REGRET) =>
  render(<RegretPanel regret={regret} label={(t) => `Team ${t}`} mine={mine} />);

const lead = () => screen.getByRole("region", { name: "Points left on the bench" });

describe("lineup regret for your own team", () => {
  it("says what you left, your place and the weeks it cost you", () => {
    show(2);
    expect(within(lead()).getByText("Your bench")).toBeTruthy();
    expect(lead().textContent).toContain("2nd most of 3. It never cost you a win.");
    expect(lead().textContent).toContain("Left the most: Team 1, 60.0 pts.");
  });

  it("lists your three worst weeks when none is among the league's", () => {
    show(2);
    expect(screen.getByRole("heading", { name: "Yours" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "The league's" })).toBeTruthy();
    expect(document.querySelectorAll(".otb-yours > li")).toHaveLength(2);
  });

  it("puts your costly weeks first when the league's list has them", () => {
    show(1);
    expect(lead().textContent).toContain(
      "The most of all 3 teams. Cost you 2 wins: weeks 1 and 2.",
    );
    expect(lead().textContent).not.toContain("Left the most:");
    expect(screen.queryByRole("heading", { name: "The league's" })).toBeNull();
    expect(document.querySelectorAll(".otb-week")).toHaveLength(1);
  });

  it("praises the fewest", () => {
    expect(standingWords(REGRET.teams, REGRET.teams[2]!)).toBe(
      "You left the fewest of all 3 teams.",
    );
    expect(costWords(team(1, 5, [2]))).toBe("Cost you 1 win: week 2.");
  });

  it("is the page as before without a team", () => {
    show(undefined);
    expect(within(lead()).getByText("Left the most")).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Yours" })).toBeNull();
  });

  it("says no words about wins without opponents, and nothing lost", () => {
    show(3, { ...REGRET, opponentsKnown: false });
    expect(lead().textContent).not.toContain("win");
    cleanup();
    show(3, { ...REGRET, teams: [team(1, 60), team(3, 0)], blunders: [] });
    expect(screen.getByText("Every lineup of yours was the best one.")).toBeTruthy();
    expect(screen.queryByText("Every lineup was the best one. Nothing to show.")).toBeNull();
  });
});
