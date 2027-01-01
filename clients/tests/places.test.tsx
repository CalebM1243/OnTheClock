// @vitest-environment happy-dom
/** "Where you may finish" on Playoff odds (issue #2306). */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { PlayoffOdds } from "../src/core/api.gen";
import { byes, likeliest, Places } from "../src/league/Places";

afterEach(cleanup);

const row = (team: number, places: number[]) => ({ team, playoffs: [], title: [], places });

const ODDS = {
  inSeason: true,
  bracket: null,
  mine: 1,
  playoffTeams: 3,
  teamNames: { "1": "Tackle Box", "2": "Hail Marys", "3": "Punt Intended", "4": "Goal Line" },
  teams: [
    row(1, [0.1, 0.2, 0.66, 0.04]),
    row(2, [0.9, 0.1, 0, 0]),
    row(3, [0, 0.695, 0.3, 0.005]),
    row(4, [0, 0.005, 0.04, 0.955]),
  ],
} as unknown as PlayoffOdds;

const texts = (selector: string): string[] =>
  [...document.querySelectorAll(selector)].map((el) => el.textContent);

describe("the card", () => {
  it("leads with your likeliest place and lists every one", () => {
    render(<Places odds={ODDS} team={1} />);
    screen.getByRole("heading", { name: "Where you may finish" });
    expect(document.querySelector(".otl-places-big")?.textContent).toBe(
      "3rd is the likeliest, 66%",
    );
    expect(texts(".otl-places-bars li")).toEqual(["1st10%", "2nd20%", "3rd66%", "4th4%"]);
  });

  it("orders the grid by where teams are headed, and says each cell in words", () => {
    render(<Places odds={ODDS} team={1} />);
    expect(texts("tbody th")).toEqual(["Hail Marys", "Punt Intended", "Tackle Box", "Goal Line"]);
    screen.getByText("Hail Marys, 2nd place, 10%");
    screen.getByText("Punt Intended, 4th place, under 1%");
  });

  it("names the three likeliest to be last, and you", () => {
    render(<Places odds={ODDS} team={2} />);
    screen.getByRole("heading", { name: "Where Hail Marys may finish" });
    expect(texts(".otl-places-last li")).toEqual([
      "Goal Line96%",
      "You4%",
      "Punt Intendedunder 1%",
    ]);
  });

  it("is not there once the season is over, or without places", () => {
    for (const odds of [
      { ...ODDS, inSeason: false },
      { ...ODDS, teams: [row(1, [])] },
    ]) {
      const { container } = render(<Places odds={odds} team={1} />);
      expect(container.childElementCount).toBe(0);
    }
  });
});

it("knows the weeks off and the likeliest place", () => {
  expect([2, 4, 5, 6, 7, 8].map(byes)).toEqual([0, 0, 3, 2, 1, 0]);
  expect(likeliest([0.4, 0.4, 0.2])).toBe(1);
});
