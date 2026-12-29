/** The Standings page under More: records in the order of the race. */
import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { LineupOut, LuckOut, TradeLeagueOut } from "../src/core/api.gen";
import { rosterOrder } from "../src/league/TeamRoster";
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
      .map((row) => {
        // The columns a laptop shows in place of the line under the name.
        const wide = [...row.querySelectorAll(".otl-stand-wide")].map((col) => col.textContent);
        expect(wide.join(" ")).toMatch(/^[\d,.]+ points for, +[\d,.]+ against, $/);
        const narrow = row.cloneNode(true) as HTMLElement;
        narrow.querySelectorAll(".otl-stand-wide").forEach((col) => col.remove());
        return narrow.textContent.replace(/\s+/g, " ").trim();
      });
    expect(rows).toEqual([
      "1 Team 2 1,380.3 for 998.0 against 4-0 first",
      "2 Team 3 455.5 for 997.0 against 2-2 2 back",
      "3 Team 1 400.0 for 999.0 against 2-2 2 back",
      "4 Team 4 300.0 for 996.0 against 1-2-1 2.5 back",
    ]);
    expect(screen.getByRole("heading", { name: "Standings after 4 weeks" })).toBeTruthy();
    // An upright phone hides the page's name, which the way back has just said.
    expect(document.querySelector(".otl-again")?.textContent).toBe("Standings ");
    // An upright phone hides the page's name, which "‹ Standings" has just said.
    expect(document.querySelector(".otl-again")?.textContent).toBe("Standings ");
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

const player = (id: string, name: string, rosPoints: number, unrated = false) => ({
  playerId: id,
  name,
  position: "RB",
  team: "KC",
  injury: null,
  rosPoints,
  ...(unrated ? { unrated } : {}),
});

const LEAGUE: TradeLeagueOut = {
  deadlineAt: null,
  deadlineWeek: null,
  keepsPlayers: false,
  maxPlayers: 4,
  projectionsAt: null,
  week: 5,
  weeklySource: "Sleeper",
  weeksCounted: 9,
  teams: [
    {
      teamId: "3",
      label: "Team 3",
      mine: false,
      record: "2-2",
      tendency: null,
      reserve: ["b"],
      players: [
        player("a", "Al Low", 80),
        player("b", "Bo High", 140),
        player("c", "Cy Kick", 0, true),
      ],
    },
    {
      teamId: "2",
      label: "Team 2",
      mine: true,
      record: "4-0",
      tendency: null,
      reserve: [],
      players: [],
    },
  ],
};

describe("a team's players", () => {
  it("orders them best first, those we don't rate last", () => {
    expect(rosterOrder(LEAGUE.teams[0]!).map((p) => p.name)).toEqual([
      "Bo High",
      "Al Low",
      "Cy Kick",
    ]);
  });
});

describe("if the scores hold", () => {
  const score = (id: number, points: number, left = 1) => ({
    teamId: String(id),
    name: `Team ${id}`,
    points,
    left,
    chance: null,
    projected: null,
  });
  const lineup = (left = 1, asOf: string | null = null) =>
    ({
      week: 5,
      around: {
        asOf,
        before: false,
        idle: [],
        ranked: [],
        games: [
          { first: score(3, 130, left), second: score(2, 90, left) },
          { first: score(1, 100, left), second: score(4, 80, left) },
        ],
      },
      best: [],
      live: undefined,
    }) as unknown as LineupOut;
  const week = (left?: number, asOf?: string | null) => ({
    lineup: lineup(left, asOf ?? null),
    regularWeeks: 14,
    now: Date.parse("2026-10-11T20:00:00Z"),
  });
  const names = (): string[] =>
    [...document.querySelectorAll(".otl-stand .otl-team-name")].map((n) => n.textContent);
  const tap = (name: string): void => {
    fireEvent.click(screen.getByRole("button", { name }));
  };

  it("opens on the week's order while games are on, with who moved and your sentence", () => {
    render(<StandingsPanel luck={LUCK} label={label} mine={3} week={week()} />);
    expect(screen.getByRole("heading", { name: "Week 5, if scores hold" })).toBeTruthy();
    expect(names()).toEqual(["Team 2", "Team 3", "Team 1", "Team 4"]);
    expect(screen.getByText("If scores hold: 3-2, still 2nd.")).toBeTruthy();
    expect(screen.queryByText(/up 1 place/)).toBeNull();
    // The card's record is the projected one here, so its heading says so.
    expect(screen.getByRole("region", { name: "Your place if scores hold" })).toBeTruthy();
    tap("Now");
    expect(screen.getByRole("region", { name: "Your place" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Standings after 4 weeks" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Now" }).getAttribute("aria-pressed")).toBe("true");
  });

  it("marks a team that moved, and draws the playoff line under the new order", () => {
    const luck: LuckOut = { weeks: [4], teams: [team(1, 1, 0, 100), team(2, 0, 1, 90)] };
    const games = [{ first: score(2, 150), second: score(1, 20) }];
    const given = week();
    given.lineup = { ...given.lineup, around: { ...given.lineup.around!, games } };
    render(<StandingsPanel luck={luck} label={label} mine={2} playoffTeams={1} week={given} />);
    expect(names()).toEqual(["Team 2", "Team 1"]);
    expect(screen.getByText("If scores hold: 1-1, up from 2nd to 1st.")).toBeTruthy();
    const [first, second] = within(screen.getByRole("list")).getAllByRole("listitem");
    expect(first!.textContent).toContain("up 1 place");
    expect(first!.getAttribute("data-cut")).toBe("true");
    expect(second!.textContent).toContain("down 1 place");
  });

  it("opens on Now once nobody has anything left to play, the switch still there", () => {
    render(<StandingsPanel luck={LUCK} label={label} week={week(0)} />);
    expect(screen.getByRole("heading", { name: "Standings after 4 weeks" })).toBeTruthy();
    tap("If scores hold");
    expect(screen.getByRole("heading", { name: "Week 5, if scores hold" })).toBeTruthy();
  });

  it("keeps the view it opened on when the last game ends", () => {
    const page = render(<StandingsPanel luck={LUCK} label={label} week={week()} />);
    page.rerender(<StandingsPanel luck={LUCK} label={label} week={week(0)} />);
    expect(screen.getByRole("heading", { name: "Week 5, if scores hold" })).toBeTruthy();
  });

  it("says how old an ESPN league's scores are", () => {
    render(<StandingsPanel luck={LUCK} label={label} week={week(1, "2026-10-11T18:00:00Z")} />);
    expect(screen.getByText(/when your league was last read on ESPN/)).toBeTruthy();
  });

  it("has no switch when the week can't be added", () => {
    const given = week();
    given.lineup = { ...given.lineup, week: 9 };
    render(<StandingsPanel luck={LUCK} label={label} week={given} />);
    expect(screen.queryByRole("group", { name: "Which standings to show" })).toBeNull();
    expect(screen.getByRole("heading", { name: "Standings after 4 weeks" })).toBeTruthy();
  });
});
