/** The Standings page under More: records in the order of the race. */
import { cleanup, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { LuckOut } from "../src/core/api.gen";
import { gamesBehind, StandingsPanel, standingsOrder } from "../src/league/Standings";

afterEach(cleanup);

function team(id: number, wins: number, losses: number, pointsFor: number, ties = 0) {
  return {
    team: id,
    wins,
    losses,
    ties,
    allPlayWins: 0,
    allPlayLosses: 0,
    allPlayTies: 0,
    expectedWins: wins,
    luck: 0,
    pointsFor,
    pointsAgainst: 1000 - id,
    byWeek: [],
  };
}

const LUCK: LuckOut = {
  weeks: [1, 2, 3, 4],
  teams: [team(1, 2, 2, 400), team(2, 4, 0, 1380.25), team(3, 2, 2, 455.5), team(4, 1, 2, 300, 1)],
};
const label = (id: number): string => `Team ${id}`;

describe("the order of the race", () => {
  it("is best record first, then most points for, a tie counting half a win", () => {
    expect(standingsOrder(LUCK.teams).map((t) => t.team)).toEqual([2, 3, 1, 4]);
    expect(standingsOrder([team(1, 1, 1, 10), team(2, 0, 0, 99, 2)]).map((t) => t.team)).toEqual([
      2, 1,
    ]);
    // Before any game: by points for, then by team, never by a division by nothing.
    expect(standingsOrder([team(2, 0, 0, 0), team(1, 0, 0, 0)]).map((t) => t.team)).toEqual([1, 2]);
  });

  it("counts games behind as half the gap in wins plus the gap in losses", () => {
    const leader = team(2, 4, 0, 0);
    expect(gamesBehind(team(1, 2, 2, 0), leader)).toBe(2);
    expect(gamesBehind(team(4, 1, 2, 0, 1), leader)).toBe(2.5);
    expect(gamesBehind(leader, leader)).toBe(0);
  });
});

describe("the Standings page", () => {
  it("lists every team with its record, points and games back", () => {
    render(<StandingsPanel luck={LUCK} label={label} mine={3} />);
    const list = screen.getByRole("list");
    const rows = within(list)
      .getAllByRole("listitem")
      .map((row) => row.textContent.replace(/\s+/g, " ").trim());
    expect(rows).toEqual([
      "1 Team 2 1,380.3 for 998.0 against 4-0 first",
      "2 Team 3 455.5 for 997.0 against 2-2 2 back",
      "3 Team 1 400.0 for 999.0 against 2-2 2 back",
      "4 Team 4 300.0 for 996.0 against 1-2-1 2.5 back",
    ]);
    expect(screen.getByRole("heading", { name: "Standings after 4 weeks" })).toBeTruthy();
  });

  it("says your own place first, and leaves that card out when it is not known", () => {
    const { unmount } = render(<StandingsPanel luck={LUCK} label={label} mine={3} />);
    const yours = screen.getByRole("region", { name: "Your place" });
    expect(yours.textContent).toContain("2nd of 4");
    expect(yours.textContent).toContain("2-2, 2 games behind · 455.5 points for");
    unmount();
    render(<StandingsPanel luck={LUCK} label={label} mine={2} />);
    expect(screen.getByRole("region", { name: "Your place" }).textContent).toContain(
      "4-0, in first",
    );
    cleanup();
    render(<StandingsPanel luck={LUCK} label={label} />);
    expect(screen.queryByRole("region", { name: "Your place" })).toBeNull();
  });

  it("draws the playoff line under the last place that makes it, when it knows how many do", () => {
    const { container, unmount } = render(
      <StandingsPanel luck={LUCK} label={label} playoffTeams={2} />,
    );
    const cut = [...container.querySelectorAll("li")].map((li) => li.getAttribute("data-cut"));
    expect(cut).toEqual(["false", "true", "false", "false"]);
    expect(container.textContent).toContain("last of the 2 playoff places");
    unmount();
    const all = render(<StandingsPanel luck={LUCK} label={label} playoffTeams={4} />);
    expect(all.container.querySelector('li[data-cut="true"]')).toBeNull();
    expect(all.container.textContent).not.toContain("playoff places");
  });

  it("says why it is empty before a game has been played", () => {
    render(<StandingsPanel luck={null} label={label} platform="sleeper" />);
    expect(screen.queryByRole("list")).toBeNull();
    expect(document.body.textContent).toMatch(/matchups|games/i);
  });
});
