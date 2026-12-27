/** The Standings page under More: records in the order of the race. */
import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { LuckOut, TradeLeagueOut } from "../src/core/api.gen";
import type { LeagueFetch } from "../src/league/load";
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

function asking(...replies: readonly { status: number; body: unknown }[]) {
  let n = 0;
  const fetch = vi.fn<LeagueFetch>(() => {
    const reply = replies[Math.min(n++, replies.length - 1)]!;
    return Promise.resolve({ status: reply.status, json: () => Promise.resolve(reply.body) });
  });
  return {
    fetch,
    serverUrl: "https://x.test",
    token: "league-token-0123456789",
    platform: "sleeper" as const,
    leagueId: "77",
    username: "me",
  };
}

describe("a team's players, under its row", () => {
  it("orders them best first, those we don't rate last", () => {
    expect(rosterOrder(LEAGUE.teams[0]!).map((p) => p.name)).toEqual([
      "Bo High",
      "Al Low",
      "Cy Kick",
    ]);
  });

  it("opens under the row that is tapped, asking for the rosters once", async () => {
    const ask = asking({ status: 200, body: LEAGUE });
    render(<StandingsPanel luck={LUCK} label={label} asking={ask} />);
    expect(ask.fetch).not.toHaveBeenCalled();
    const row = screen.getByRole("button", { name: /Team 3/ });
    expect(row.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(row);
    expect(row.getAttribute("aria-expanded")).toBe("true");
    const players = await screen.findByRole("list", { name: "Team 3's players" });
    const rows = within(players)
      .getAllByRole("listitem")
      .map((li) => li.textContent.replace(/\s+/g, " ").trim());
    expect(rows[0]).toContain("Bo High");
    expect(rows[0]).toContain("Reserve");
    expect(rows[0]).toContain("140 pts");
    expect(rows[2]).toContain("Cy Kick");
    expect(rows[2]).toContain("not rated");
    expect(screen.getByText(/Points expected over the next 9 weeks/)).toBeTruthy();
    expect(String(ask.fetch.mock.calls[0]?.[0])).toContain("/leagues/77/trade-league?user=me");
    // A second team reads the same answer; closing takes the players away.
    fireEvent.click(screen.getByRole("button", { name: /Team 2/ }));
    expect(await screen.findByText("No players to show for Team 2.")).toBeTruthy();
    const asked = ask.fetch.mock.calls.map(([url]) => url);
    expect(asked.filter((url) => url.includes("/trade-league"))).toHaveLength(1);
    fireEvent.click(row);
    expect(screen.queryByRole("list", { name: "Team 3's players" })).toBeNull();
  });

  // ESPN numbers a league's teams from 1 with gaps: a row must find its team by its number,
  // never by its place in the list.
  it("opens each ESPN team's own players where the team numbers have a gap", async () => {
    const numbers = [1, 2, 3, 4, 5, 6, 8, 9, 10, 11, 12, 13];
    const luck: LuckOut = {
      weeks: [1],
      teams: numbers.map((id, at) => team(id, at % 2, 1 - (at % 2), 100 + at)),
    };
    const league: TradeLeagueOut = {
      ...LEAGUE,
      teams: numbers.map((id) => ({
        ...LEAGUE.teams[0]!,
        teamId: String(id),
        label: `Team ${id}`,
        reserve: [],
        players: [player(String(1000 + id), `Player of ${id}`, 10)],
      })),
    };
    const ask = { ...asking({ status: 200, body: league }), platform: "espn" as const };
    render(<StandingsPanel luck={luck} label={label} asking={ask} />);
    for (const id of numbers) {
      fireEvent.click(screen.getByRole("button", { name: new RegExp(`Team ${id}(?!\\d)`) }));
      const players = await screen.findByRole("list", { name: `Team ${id}'s players` });
      expect(within(players).getByRole("listitem").textContent).toContain(`Player of ${id}`);
    }
    expect(String(ask.fetch.mock.calls[0]?.[0])).toContain("/api/v1/espn/leagues/77/trade-league");
  });

  it("offers to try again when the rosters can't be read", async () => {
    const ask = asking({ status: 500, body: {} }, { status: 200, body: LEAGUE });
    render(<StandingsPanel luck={LUCK} label={label} asking={ask} />);
    fireEvent.click(screen.getByRole("button", { name: /Team 3/ }));
    fireEvent.click(await screen.findByRole("button", { name: /^Try again/ }));
    expect(await screen.findByRole("list", { name: "Team 3's players" })).toBeTruthy();
  });

  it("leaves the rows as they were where there is nothing to ask", () => {
    render(<StandingsPanel luck={LUCK} label={label} />);
    expect(screen.queryByRole("button")).toBeNull();
    expect(document.body.textContent).not.toContain("Tap a team");
  });
});
