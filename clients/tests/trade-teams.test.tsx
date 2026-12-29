import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { StrengthsOut, TradeLeagueOut } from "../src/core/api.gen";
import type { LeagueFetch, Platform } from "../src/league/load";
import { TradeAnalyzer } from "../src/league/TradeAnalyzer";
import { ordered, thirdOf } from "../src/league/TradeTeams";

afterEach(cleanup);

const SERVER = "https://ontheclock.example";
const TOKEN = "league-token-0123456789";

function p(id: string, name: string, position: string, rosPoints = 50) {
  return { playerId: id, name, position, team: "KC", injury: null, rosPoints };
}

function team(
  teamId: string,
  mine: boolean,
  record: string,
  players = [p(`r${teamId}`, `Back ${teamId}`, "RB")],
) {
  return { teamId, label: `Club ${teamId}`, mine, record, tendency: null, reserve: [], players };
}

function league(count: number, more: Partial<TradeLeagueOut> = {}): TradeLeagueOut {
  return {
    week: 9,
    weeksCounted: 6,
    projectionsAt: null,
    maxPlayers: 10,
    weeklySource: "sleeper",
    deadlineAt: null,
    deadlineWeek: null,
    keepsPlayers: false,
    teams: Array.from({ length: count }, (_, i) =>
      team(String(i + 1), i === 1, `${count - i}-${i}`),
    ),
    ...more,
  };
}

/** Team n is nth at RB and nth from last at QB. */
function strengths(count: number, positions = ["QB", "RB"]): StrengthsOut {
  return {
    week: 9,
    weeks: 6,
    teams: Array.from({ length: count }, (_, i) => ({
      team: i + 1,
      positions: positions.map((position) => ({
        position,
        points: 10,
        place: position === "QB" ? count - i : i + 1,
      })),
    })),
  };
}

const answer = (body: unknown) => ({ status: 200, json: () => Promise.resolve(body) });

function show(
  found: TradeLeagueOut,
  spots: StrengthsOut = strengths(found.teams.length),
  platform: Platform = "sleeper",
) {
  const asked: string[] = [];
  const fetch: LeagueFetch = (url) => {
    asked.push(url);
    if (url.endsWith("/strengths")) return Promise.resolve(answer(spots));
    if (url.endsWith("/trade-ideas")) {
      return Promise.resolve(
        answer({ week: 9, weeksCounted: 6, hidden: false, unavailable: null, ideas: [] }),
      );
    }
    return Promise.resolve(answer(found));
  };
  render(
    <TradeAnalyzer
      serverUrl={SERVER}
      fetch={fetch}
      token={TOKEN}
      platform={platform}
      leagueId="55"
      username="me"
    />,
  );
  return { asked };
}

const openTeams = async () => fireEvent.click(await screen.findByRole("button", { name: "Teams" }));

const rowNames = () =>
  screen.getAllByRole("rowheader").map((h) => h.textContent?.replace(" (you)", "").trim() ?? "");

describe("the Teams grid", () => {
  it.each([10, 12, 14])("shows %i teams, yours first and the rest by record", async (count) => {
    const { asked } = show(league(count));
    await openTeams();
    await screen.findByRole("table");
    expect(rowNames().slice(0, 3)).toEqual(["Club 2", "Club 1", "Club 3"]);
    expect(rowNames()).toHaveLength(count);
    expect(screen.getAllByRole("columnheader").map((h) => h.textContent)).toEqual([
      "Team",
      "QB",
      "RB",
    ]);
    expect(asked.filter((u) => u.endsWith("/strengths"))).toHaveLength(1);
  });

  it("sorts by a position on a second ask only, yours still first", async () => {
    show(league(4));
    await openTeams();
    const qb = await screen.findByRole("button", { name: "QB" });
    expect(qb.getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(qb);
    expect(rowNames()).toEqual(["Club 2", "Club 4", "Club 3", "Club 1"]);
    fireEvent.click(qb);
    expect(rowNames()).toEqual(["Club 2", "Club 1", "Club 3", "Club 4"]);
  });

  it("shows the columns the league starts, superflex with no kicker included", async () => {
    show(league(10), strengths(10, ["QB", "RB", "WR", "TE", "DEF"]), "espn");
    await openTeams();
    await screen.findByRole("table");
    expect(screen.queryByRole("columnheader", { name: "K" })).toBeNull();
    expect(screen.getByRole("columnheader", { name: "DEF" })).toBeTruthy();
  });

  it("gives a team with no players a dash in every column", async () => {
    const found = league(4);
    const teams = [...found.teams.slice(0, 3), team("4", false, "0-0", [])];
    show({ ...found, teams }, strengths(3));
    await openTeams();
    const row = (await screen.findByRole("rowheader", { name: /Club 4/ })).closest("tr")!;
    expect(
      within(row)
        .getAllByRole("cell")
        .map((c) => c.textContent),
    ).toEqual(["–", "–"]);
    fireEvent.click(within(row).getByRole("button"));
    expect(screen.getByText("This team has no players.")).toBeTruthy();
  });

  it("opens a team, and checks a trade with it with nobody chosen", async () => {
    show(league(4));
    await openTeams();
    fireEvent.click(await screen.findByRole("button", { name: /Club 3/ }));
    expect(screen.getByRole("heading", { level: 3, name: "Club 3" })).toBeTruthy();
    const card = within(
      screen.getByRole("heading", { level: 3, name: "Club 3" }).closest("section")!,
    );
    expect(card.getByText("Back 3")).toBeTruthy();
    expect(card.getByText("Back 2")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Check a trade with them" }));
    expect(screen.getByLabelText("You get: team")).toHaveProperty("value", "3");
    expect(screen.queryByRole("button", { name: /^Remove/ })).toBeNull();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("asks for ideas at the position the teams are sorted by", async () => {
    const { asked } = show(league(4), strengths(4, ["QB", "RB"]));
    await openTeams();
    fireEvent.click(await screen.findByRole("button", { name: "RB" }));
    fireEvent.click(screen.getByRole("button", { name: /Club 3/ }));
    fireEvent.click(screen.getByRole("button", { name: "Find a trade for a running back" }));
    const rb = await screen.findByRole("button", { name: "RB", pressed: true });
    expect(rb).toBeTruthy();
    expect(asked.some((u) => u.endsWith("/trade-ideas"))).toBe(true);
  });

  it("is offered beside the ideas, once, while nothing is chosen", async () => {
    show(league(4));
    const link = await screen.findByRole("button", { name: "See what each team needs" });
    expect(screen.queryByRole("button", { name: /Not sure whom to ask\?/ })).toBeNull();
    fireEvent.click(link);
    expect(await screen.findByRole("table")).toBeTruthy();
  });

  it("is offered from the empty second side where there are no ideas", async () => {
    show(league(4, { keepsPlayers: true }));
    fireEvent.click(
      await screen.findByRole("button", { name: /Not sure whom to ask\?.*strong and thin spots/ }),
    );
    expect(await screen.findByRole("table")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "See what each team needs" })).toBeNull();
  });

  it("is there for a league that keeps players, saying this season, with no ideas", async () => {
    show(league(4, { keepsPlayers: true }));
    await openTeams();
    expect(await screen.findByText(/weeks left this season/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Find a trade" })).toBeNull();
  });

  it.each([
    ["after the deadline", { deadlineWeek: 8 }],
    ["with trades switched off", { tradesOff: true }],
  ])("is not offered %s", async (_, more) => {
    show(league(4, more));
    await screen.findByLabelText("You get: team");
    expect(screen.queryByRole("button", { name: "Teams" })).toBeNull();
    expect(screen.queryByRole("button", { name: /Not sure whom|each team needs/ })).toBeNull();
  });
});

describe("the places", () => {
  it("fall into thirds", () => {
    expect([1, 4, 5, 8, 9, 12].map((n) => thirdOf(n, 12))).toEqual([
      "top",
      "top",
      "middle",
      "middle",
      "bottom",
      "bottom",
    ]);
  });

  it("count a tie as half a win, and put a team with no place last", () => {
    const teams = [team("1", false, "3-3"), team("2", false, "3-2-1"), team("3", true, "0-6")];
    expect(ordered(teams, new Map(), null).map((t) => t.teamId)).toEqual(["3", "2", "1"]);
    const places = new Map([["2", new Map([["RB", 1]])]]);
    expect(ordered(teams, places, "RB").map((t) => t.teamId)).toEqual(["3", "2", "1"]);
  });
});
