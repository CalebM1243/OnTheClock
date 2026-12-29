/** All rosters (issue #2309): every team's players side by side. */
import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { TradeLeagueOut, TradePlayerOut, TradeTeamOut } from "../src/core/api.gen";
import { choices, columns, hasPoints, winsOf } from "../src/league/all-rosters";
import { RostersBoard } from "../src/league/AllRosters";
import { takeTradeTeam } from "../src/player/trade-wish";

afterEach(() => {
  cleanup();
  takeTradeTeam();
});

function p(id: string, name: string, position: string, rosPoints: number): TradePlayerOut {
  return { playerId: id, name, position, team: "KC", injury: null, rosPoints };
}

function team(
  teamId: string,
  label: string,
  record: string,
  players: TradePlayerOut[],
  over: Partial<TradeTeamOut> = {},
): TradeTeamOut {
  return { teamId, label, mine: false, record, tendency: null, reserve: [], players, ...over };
}

const LEAGUE: TradeLeagueOut = {
  week: 9,
  weeksCounted: 7,
  projectionsAt: "2026-12-15T12:00:00Z",
  maxPlayers: 10,
  weeklySource: "sleeper",
  deadlineAt: null,
  deadlineWeek: null,
  keepsPlayers: false,
  teams: [
    team("1", "Rams", "8-1", [p("a", "Big Back", "RB", 100), p("b", "Small Back", "RB", 40)]),
    team("2", "Lambs", "3-6", [p("c", "Mine Back", "RB", 60), p("d", "Wide One", "WR", 90)], {
      mine: true,
    }),
    team(
      "3",
      "Cubs",
      "3-5-1",
      [
        p("e", "Zed Back", "RB", 150),
        { ...p("f", "No Number", "RB", 0), unrated: true },
        { ...p("g", "Hurt Guy", "WR", 30), injury: "IR" },
        p("h", "Tackler", "LB", 20),
      ],
      { reserve: ["g"] },
    ),
    team("4", "Gone", "1-8", []),
  ],
};

const labels = (league = LEAGUE, order: "table" | "strongest" | "name" = "table") =>
  columns(league, "All", order).map((c) => c.team.label);

describe("the columns", () => {
  it("put yours first, then the chosen order, and leave out a team with no roster", () => {
    expect(labels()).toEqual(["Lambs", "Rams", "Cubs"]);
    expect(labels(LEAGUE, "name")).toEqual(["Lambs", "Cubs", "Rams"]);
    expect(labels(LEAGUE, "strongest")).toEqual(["Lambs", "Cubs", "Rams"]);
  });

  it("order equal records by points scored, as Standings does", () => {
    const one = [p("a", "Back", "RB", 10)];
    const league = {
      ...LEAGUE,
      teams: [
        team("1", "Ants", "5-5", one, { pointsFor: 900 }),
        team("2", "Bees", "5-5", one, { pointsFor: 1100 }),
        team("3", "Cats", "6-4", one, { pointsFor: 800 }),
      ],
    };
    expect(labels(league)).toEqual(["Cats", "Bees", "Ants"]);
  });

  it("count a tie as half a win", () => {
    expect(winsOf("3-5-1")).toBe(3.5);
    expect(winsOf("8-1")).toBe(8);
  });

  it("group by position, best first, no number last, reserve apart and out of the sum", () => {
    const cubs = columns(LEAGUE, "All", "name")[1];
    expect(cubs?.groups.map(([g, players]) => [g, players.map((x) => x.name)])).toEqual([
      ["RB", ["Zed Back", "No Number"]],
      ["Defenders", ["Tackler"]],
    ]);
    expect(cubs?.reserve.map((x) => x.name)).toEqual(["Hurt Guy"]);
    expect(columns(LEAGUE, "RB", "strongest").map((c) => [c.team.label, c.sum])).toEqual([
      ["Lambs", 60],
      ["Cubs", 150],
      ["Rams", 140],
    ]);
  });

  it("offer a chip for defenders only where the league has them", () => {
    expect(choices(LEAGUE)).toContain("Defenders");
    expect(choices({ ...LEAGUE, teams: LEAGUE.teams.slice(0, 2) })).not.toContain("Defenders");
  });

  it("go by name with no points to count", () => {
    for (const over of [{ weeksCounted: 0 }, { projectionsAt: null }]) {
      const league = { ...LEAGUE, ...over };
      expect(hasPoints(league)).toBe(false);
      expect(columns(league, "RB", "name")[2]?.groups[0]?.[1].map((x) => x.name)).toEqual([
        "Big Back",
        "Small Back",
      ]);
    }
  });
});

function draw(league: TradeLeagueOut = LEAGUE) {
  const open = vi.fn();
  render(
    <RostersBoard
      league={league}
      onOpenTab={open}
      now={() => Date.parse("2026-12-28T00:00:00Z")}
      serverUrl="https://ontheclock.example"
      fetch={vi.fn()}
      storage={{ getItem: () => null, setItem: () => undefined }}
      token="league-token-0123456789"
      onKey={() => undefined}
      platform="sleeper"
    />,
  );
  return open;
}

const column = (name: RegExp) => screen.getByRole("region", { name });

describe("the All rosters page", () => {
  it("shows every team with its players and points, in the Trades tab's words", () => {
    draw();
    expect(screen.getByText("Numbers are expected points over the 7 weeks counted.")).toBeTruthy();
    expect(column(/Lambs/).textContent).toContain("(you)");
    expect(column(/Cubs/).textContent).toContain("no number");
    expect(column(/Cubs/).textContent).toContain("Injured reserve");
    expect(screen.queryByRole("region", { name: /Gone/ })).toBeNull();
  });

  it("keeps the positions on one line on an upright phone, and only them", () => {
    draw();
    const group = (name: string): DOMTokenList => screen.getByRole("group", { name }).classList;
    expect(group("Position").contains("otl-ros-one")).toBe(true);
    expect(group("Order of the teams").contains("otl-ros-one")).toBe(false);
  });

  it("shows one position and its sum", () => {
    draw();
    fireEvent.click(screen.getByRole("button", { name: "RB" }));
    expect(column(/Rams/).textContent).toContain("140 pts");
    expect(column(/Lambs/).textContent).not.toContain("Wide One");
  });

  it("opens Trades with the team chosen, and not for your own", () => {
    const open = draw();
    expect(within(column(/Lambs/)).queryByRole("button", { name: /Trade with/ })).toBeNull();
    fireEvent.click(within(column(/Cubs/)).getByRole("button", { name: "Trade with this team" }));
    expect(open).toHaveBeenCalledWith("trade");
    expect(takeTradeTeam()).toBe("3");
  });

  it("keeps the rosters but no trade button once trades are off or past the deadline", () => {
    for (const over of [{ tradesOff: true }, { deadlineAt: "2026-12-01T00:00:00Z" }]) {
      draw({ ...LEAGUE, ...over });
      expect(screen.queryByRole("button", { name: "Trade with this team" })).toBeNull();
      expect(column(/Rams/).textContent).toContain("Big Back");
      cleanup();
    }
  });

  it("lists names without points or a Strongest order when no weeks are left", () => {
    draw({ ...LEAGUE, weeksCounted: 0 });
    expect(screen.getByText(/listed by name/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Strongest" })).toBeNull();
    expect(column(/Rams/).textContent).not.toContain("100");
  });

  it("moves focus to a team from the row of badges", () => {
    draw();
    fireEvent.click(screen.getByRole("button", { name: "Cubs" }));
    expect(document.activeElement?.textContent).toBe("Cubs");
  });
});
