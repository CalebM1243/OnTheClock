import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { NflScheduleOut, TradeLeagueOut } from "../src/core/api.gen";
import { saveRemembered } from "../src/dashboard/remembered";
import { PLAYERS_LATER } from "../src/league/before-start";
import { saveChoice, type LeagueFetch } from "../src/league/load";
import { loadSchedule } from "../src/schedule/load";
import { mineByClub } from "../src/schedule/mine";
import { ScheduleApp } from "../src/schedule/ScheduleApp";
import { fullWords, shortWords, weeksOf } from "../src/schedule/words";
import { DEFAULT_SETUP, saveSetup } from "../src/site/league-setup";
import { CLUBS } from "../src/teams/clubs";
import type { Hash } from "../src/teams/TeamsApp";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const SERVER = "https://otc.example";
const LEAGUE = "1180208371531350016";

/** Made up: clubs paired off in list order, everybody off in week 7. */
const SCHEDULE: NflScheduleOut = {
  season: 2026,
  week: 16,
  clubs: CLUBS.map((club, i) => ({
    team: club.code,
    weeks: Array.from({ length: 18 }, (_, w) =>
      w === 6 && i < 4
        ? null
        : { opponent: CLUBS[i ^ 1]?.code ?? "", home: i % 2 === 0, neutral: false },
    ),
  })),
};

const ROSTERS: TradeLeagueOut = {
  deadlineAt: null,
  deadlineWeek: null,
  keepsPlayers: false,
  maxPlayers: 4,
  projectionsAt: null,
  week: 16,
  weeksCounted: 2,
  weeklySource: "sleeper",
  teams: [
    {
      teamId: "1",
      label: "My Guys",
      mine: true,
      record: "1-0",
      tendency: null,
      players: [
        {
          playerId: "p1",
          name: "Al Arm",
          position: "QB",
          team: "BUF",
          injury: null,
          rosPoints: 1,
        },
      ],
      reserve: [],
    },
  ],
};

function memory() {
  const data = new Map<string, string>();
  return {
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => void data.set(key, value),
    removeItem: (key: string) => void data.delete(key),
  };
}

function signedIn(league: boolean) {
  const storage = memory();
  saveRemembered(storage, { token: "key", draftId: null, slots: {} });
  if (league) {
    saveSetup(storage, { ...DEFAULT_SETUP, source: { kind: "sleeper", id: LEAGUE } });
    saveChoice(storage, { leagueId: LEAGUE, username: "someone" });
  }
  return storage;
}

function server(body: unknown = SCHEDULE, status = 200): LeagueFetch {
  return (url: string) => {
    const roster = url.includes("/trade-league");
    const ours = url.includes("/nfl/schedule");
    return Promise.resolve({
      status: ours ? status : 200,
      json: () => Promise.resolve(roster ? ROSTERS : ours ? body : []),
    });
  };
}

const hashAt = (at: string): Hash => ({ read: () => at, watch: () => () => undefined });

function phone(): void {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: query.includes("max-width: 720px"),
    media: query,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
}

function show(league = false, fetch = server(), hash = "") {
  return render(
    <ScheduleApp serverUrl={SERVER} storage={signedIn(league)} fetch={fetch} hash={hashAt(hash)} />,
  );
}

const grid = () => screen.findByRole("table");

describe("the words", () => {
  it("says home, away, neutral and bye", () => {
    const game = { opponent: "KC", home: false, neutral: false };
    expect(shortWords(game)).toBe("@KC");
    expect(shortWords({ ...game, home: true })).toBe("vs KC");
    expect(shortWords({ ...game, neutral: true })).toBe("vs KC, neutral");
    expect(shortWords(null)).toBe("Bye");
    expect(fullWords(game)).toBe("away at Chiefs");
    expect(fullWords({ ...game, home: true })).toBe("home against Chiefs");
    expect(fullWords({ ...game, neutral: true })).toBe("against Chiefs at a neutral site");
    expect(fullWords(null)).toBe("bye week");
  });

  it("picks the weeks of each choice", () => {
    expect(weeksOf("all", 16)).toHaveLength(18);
    expect(weeksOf("ahead", 16)).toEqual([16, 17, 18]);
    expect(weeksOf("ahead", null)).toHaveLength(18);
    expect(weeksOf("playoffs", 3)).toEqual([15, 16, 17]);
  });
});

it("sorts your players by club under the codes the site writes", () => {
  const mine = mineByClub({
    ...ROSTERS,
    teams: [
      {
        ...ROSTERS.teams[0]!,
        players: [
          { ...ROSTERS.teams[0]!.players[0]!, team: "WSH" },
          { ...ROSTERS.teams[0]!.players[0]!, playerId: "p2", team: null },
        ],
      },
    ],
  });
  expect([...mine.keys()]).toEqual(["WAS"]);
});

it("turns a failed or strange read into a problem", async () => {
  const bad = await loadSchedule(server({ nonsense: 1 }), SERVER, "key");
  expect(bad.kind).toBe("problem");
  const down = await loadSchedule(server(SCHEDULE, 503), SERVER, "key");
  expect(down.kind).toBe("problem");
  const locked = await loadSchedule(server(SCHEDULE, 401), SERVER, "key");
  expect(locked.kind).toBe("needs-key");
});

describe("the grid", () => {
  it("has every club, the year, this week and the playoff weeks", async () => {
    show();
    const table = await grid();
    expect(screen.getByRole("heading", { name: "2026 NFL schedule" })).toBeTruthy();
    expect(within(table).getAllByRole("rowheader")).toHaveLength(32);
    expect(within(table).getByRole("columnheader", { name: "Week 16, this week" })).toBeTruthy();
    expect(
      within(table).getByRole("columnheader", { name: "Most leagues' playoffs" }),
    ).toBeTruthy();
    expect(within(table).getAllByText("bye week")).toHaveLength(4);
  });

  it("shows the weeks and clubs asked for, with your players under their club", async () => {
    show(true);
    await grid();
    const clubs = await screen.findByRole("group", { name: "Clubs" });
    expect(screen.getByRole("button", { name: "Al Arm" })).toBeTruthy();
    fireEvent.click(within(clubs).getByRole("button", { name: "My players'" }));
    fireEvent.click(screen.getByRole("button", { name: "15 to 17" }));
    const table = screen.getByRole("table");
    expect(within(table).getAllByRole("rowheader")).toHaveLength(1);
    expect(table.querySelectorAll("tbody td")).toHaveLength(3);
  });

  it("offers no club choice without a league", async () => {
    show();
    await grid();
    expect(screen.queryByRole("group", { name: "Clubs" })).toBeNull();
  });

  it("says when the schedule isn't out, and when it can't be read", async () => {
    show(false, server({ season: 2027, week: null, clubs: [] }));
    expect(await screen.findByText("The 2027 schedule comes out in May.")).toBeTruthy();
    cleanup();
    show(false, server(SCHEDULE, 503));
    expect(await screen.findByText(/couldn't load the schedule/i)).toBeTruthy();
  });
});

describe("on a phone", () => {
  it("starts with the clubs", async () => {
    phone();
    show();
    expect(await screen.findByRole("region", { name: "AFC East" })).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("shows one club's weeks", async () => {
    phone();
    show(false, server(), "#team/BUF");
    const card = await screen.findByRole("region", { name: "Buffalo Bills" });
    expect(within(card).getAllByRole("listitem")).toHaveLength(18);
    expect(within(card).getByText("Week 16 (this week)")).toBeTruthy();
  });

  it("shows who is off each week", async () => {
    phone();
    show();
    fireEvent.click(await screen.findByRole("button", { name: "By week" }));
    const card = screen.getByRole("region", { name: "Byes by week" });
    await waitFor(() => expect(within(card).getAllByText("No byes")).toHaveLength(17));
    expect(within(card).getByRole("link", { name: "Bills" })).toBeTruthy();
  });
});

describe("a finished league", () => {
  it("leaves your players out without saying a fault", async () => {
    const over = "This league's season ended after week 17.";
    const fetch: LeagueFetch = (url) =>
      Promise.resolve({
        status: url.includes("/nfl/schedule") ? 200 : 409,
        json: () => Promise.resolve(url.includes("/nfl/schedule") ? SCHEDULE : { detail: over }),
      });
    show(true, fetch);
    await grid();
    await new Promise((done) => setTimeout(done, 50));
    expect(screen.queryByText(/couldn't be read/)).toBeNull();
    expect(screen.queryByRole("button", { name: "My players'" })).toBeNull();
  });
});

describe("a league that has not started", () => {
  const answering =
    (detail: string): LeagueFetch =>
    (url) =>
      Promise.resolve({
        status: url.includes("/nfl/schedule") ? 200 : 409,
        json: () => Promise.resolve(url.includes("/nfl/schedule") ? SCHEDULE : { detail }),
      });

  it.each([
    ["before the draft", "this league hasn't drafted yet"],
    ["after it", "trades are analyzed in the regular season"],
  ])("says once what is missing, %s", async (_when, detail) => {
    show(true, answering(detail));
    await grid();
    expect(await screen.findAllByText(PLAYERS_LATER)).toHaveLength(1);
    expect(screen.queryByText(/This page opens then|couldn't be read/)).toBeNull();
  });
});
