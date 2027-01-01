// The all-league team (issue #2312).
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { AllLeagueOut, AllPlayerOut, TransactionCard } from "../src/core/api.gen";
import { AllLeague, allLeagueText } from "../src/league/AllLeague";

afterEach(cleanup);

const player = (name: string, fantasyTeam: number, points: number, slot = "RB"): AllPlayerOut => ({
  playerId: name,
  name,
  position: "RB",
  team: "CHI",
  fantasyTeam,
  points,
  weeks: 1,
  slot,
});

const FOUND: AllLeagueOut = {
  first: [player("Ace Alder", 1, 210.5, "QB"), player("Bo Birch", 2, 150)],
  second: [player("Cal Cedar", 2, 100)],
  pickup: player("Dex Dunlap", 1, 90),
  benched: player("Eli Ember", 2, 80),
  weeks: 9,
  over: false,
};

const card = (allLeague: AllLeagueOut | null, mine = 1): TransactionCard =>
  ({
    teamNames: { "1": "Gravy Boat", "2": "Punt Intended" },
    mine,
    allLeague,
  }) as unknown as TransactionCard;

describe("the all-league team", () => {
  it("holds the two teams in one pair, side by side on a wide screen", () => {
    const { container } = render(<AllLeague card={card(FOUND)} />);
    expect(container.querySelectorAll(".ota-pair > section")).toHaveLength(2);
  });

  it("shows both teams, the mentions and how many are yours", () => {
    render(<AllLeague card={card(FOUND)} />);
    expect(screen.getByRole("heading", { name: "So far this season" })).toBeTruthy();
    expect(screen.getByText("You have 1 of 2 on the first team.")).toBeTruthy();
    for (const name of ["Ace Alder", "Cal Cedar", "Dex Dunlap", "Eli Ember"]) {
      expect(screen.getByText(name)).toBeTruthy();
    }
    expect(screen.getByText("1 week sat")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Copy as text" })).toBeTruthy();
  });

  it("speaks of no bench in a best ball league", () => {
    const best = { ...card(FOUND), regret: { bestBall: true } } as unknown as TransactionCard;
    const { container } = render(<AllLeague card={best} />);
    expect(screen.getByText("Best not counted")).toBeTruthy();
    expect(screen.getByText("1 week not counted")).toBeTruthy();
    expect(container.textContent).not.toMatch(/bench/i);
  });

  it("keeps each picture's tap to its own row", () => {
    const { container } = render(<AllLeague card={card(FOUND)} />);
    const rows = [...container.querySelectorAll("li")];
    expect(rows.length).toBe(5);
    for (const row of rows) expect(row.classList.contains("ot-taps")).toBe(true);
  });

  it("is too early before week 4, or without a season read", () => {
    for (const found of [null, { ...FOUND, weeks: 3 }]) {
      render(<AllLeague card={card(found)} />);
      expect(screen.getByText("Too early for an all-league team")).toBeTruthy();
      cleanup();
    }
  });

  it("copies as lines, naming the manager's team", () => {
    const text = allLeagueText({ ...FOUND, over: true }, { "1": "Gravy Boat" });
    expect(text).toBe(
      [
        "All-league team, regular season",
        "QB Ace Alder (Gravy Boat) 210.5",
        "RB Bo Birch (Team 2) 150.0",
        "Second team",
        "RB Cal Cedar (Team 2) 100.0",
      ].join("\n"),
    );
  });
});
