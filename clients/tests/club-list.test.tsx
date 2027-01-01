/** The shorter club list on NFL teams and Schedule (issue #3079). */
import { cleanup, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { NflScheduleOut, TradeLeagueOut } from "../src/core/api.gen";
import { saveRemembered } from "../src/dashboard/remembered";
import type { LeagueFetch } from "../src/league/load";
import { saveChoice } from "../src/league/load";
import { mineByClub } from "../src/schedule/mine";
import { weekLines } from "../src/schedule/week-lines";
import { DEFAULT_SETUP, saveSetup } from "../src/site/league-setup";
import { TeamList } from "../src/teams/TeamList";
import { TeamsApp } from "../src/teams/TeamsApp";

afterEach(cleanup);

const game = (opponent: string, home: boolean) => ({ opponent, home, neutral: false });
const SCHEDULE: NflScheduleOut = {
  season: 2027,
  week: 2,
  clubs: [
    { team: "LAR", weeks: [null, game("MIA", false)] },
    { team: "MIA", weeks: [null, game("LAR", true)] },
    { team: "BUF", weeks: [game("MIA", true), null] },
  ],
};

const man = (playerId: string, name: string, rosPoints: number, team = "LAR") => ({
  playerId,
  name,
  position: "RB",
  team,
  injury: null,
  rosPoints,
});
const ROSTERS = {
  deadlineAt: null,
  deadlineWeek: null,
  keepsPlayers: false,
  maxPlayers: 14,
  projectionsAt: null,
  week: 2,
  weeksCounted: 2,
  weeklySource: "sleeper",
  teams: [
    {
      teamId: "1",
      label: "Us",
      mine: true,
      record: "1-0",
      tendency: null,
      reserve: [],
      players: [1, 2, 3, 4, 5].map((n) => man(`${n}`, `Man ${n}`, n)),
    },
  ],
} satisfies TradeLeagueOut;

const link = (name: RegExp) => screen.getByRole("link", { name });

describe("this week's line", () => {
  it("says where each club plays, and a bye", () => {
    const lines = weekLines(SCHEDULE);
    expect([lines.get("LAR"), lines.get("MIA"), lines.get("BUF")]).toEqual([
      "at MIA",
      "vs LAR",
      "Bye",
    ]);
  });

  it("is left out of season and before the schedule is in", () => {
    expect(weekLines({ ...SCHEDULE, week: null }).size).toBe(0);
    expect(weekLines(null).size).toBe(0);
  });
});

describe("your players' clubs", () => {
  it("stand first, each once, with the best men's faces", () => {
    render(<TeamList yours={{ by: mineByClub(ROSTERS), source: "sleeper" }} />);
    const yours = screen.getByRole("region", { name: "Your players' clubs" });
    expect(within(yours).getByRole("link", { name: /Rams/ }).textContent).toContain(
      "Your players: Man 5, Man 4, Man 3, Man 2, Man 1",
    );
    expect(within(yours).getByText("+3")).toBeTruthy();
    expect(screen.getAllByRole("link", { name: /Rams/ })).toHaveLength(1);
    expect(screen.getAllByRole("link")).toHaveLength(32);
  });

  it("have their room held while the rosters are read", () => {
    render(<TeamList yours="reading" />);
    const yours = screen.getByRole("region", { name: "Your players' clubs" });
    expect(yours.querySelectorAll(".ont-held")).toHaveLength(12);
    expect(screen.getAllByRole("link")).toHaveLength(32);
  });
});

function store(league: boolean) {
  const data = new Map<string, string>();
  const storage = {
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => void data.set(key, value),
    removeItem: (key: string) => void data.delete(key),
  };
  saveRemembered(storage, { token: "key", draftId: null, slots: {} });
  if (league) {
    saveSetup(storage, { ...DEFAULT_SETUP, source: { kind: "sleeper", id: "9" } });
    saveChoice(storage, { leagueId: "9", username: "someone" });
  }
  return storage;
}

function open(league: boolean, schedule: number = 200) {
  const fetch: LeagueFetch = (url) => {
    const roster = url.includes("/trade-league");
    const status = url.includes("/nfl/schedule") ? schedule : 200;
    const body = roster ? ROSTERS : url.includes("/nfl/schedule") ? SCHEDULE : [];
    return Promise.resolve({ status, json: () => Promise.resolve(body) });
  };
  const hash = { read: () => "", watch: () => () => undefined };
  render(<TeamsApp serverUrl="https://x.test" storage={store(league)} fetch={fetch} hash={hash} />);
}

describe("the NFL teams page", () => {
  it("lists this week's games, with no league", async () => {
    open(false);
    await waitFor(() => expect(link(/Rams/).textContent).toContain("at MIA"));
    expect(screen.queryByRole("region", { name: "Your players' clubs" })).toBeNull();
  });

  it("puts your clubs first with a league", async () => {
    open(true);
    await waitFor(() => expect(link(/Rams/).textContent).toContain("Your players:"));
  });

  it("keeps its names when the schedule can't be read", async () => {
    open(false, 500);
    await new Promise((done) => setTimeout(done, 20));
    expect(link(/Rams/).textContent).not.toContain("MIA");
    expect(screen.getAllByRole("link", { name: /Rams|Bills/ })).toHaveLength(2);
  });
});
