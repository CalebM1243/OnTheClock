/** League history (issue #1410): champions, the all-time table and the best and worst. */
import { cleanup, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { HistoryOut, RecordOut } from "../src/core/api.gen";
import { parseDeepLink } from "../src/league/deep-link";
import { loadHistory, looksLikeHistory } from "../src/league/history-load";
import { HistoryView, seasonsIn } from "../src/league/LeagueHistory";
import { saveChoice, type LeagueFetch } from "../src/league/load";
import { LeagueApp } from "../src/league/LeagueApp";
import { linesNow, ONE_SEASON } from "../src/league/more-facts";
import { WHATS_NEW } from "../src/site/whats-new-list";
import { openTab } from "./more-tabs";

afterEach(cleanup);

const TOKEN = "league-token-0123456789";
const LEAGUE = "1180208371531350016";

const record = (team: number, wins: number, losses: number, extra = {}): RecordOut => ({
  team,
  wins,
  losses,
  ties: 0,
  pointsPerGame: 101.25,
  seasons: 3,
  season: null,
  ...extra,
});

const DATA: HistoryOut = {
  champions: [
    { season: 2025, team: 2, former: false },
    { season: 2024, team: null, former: true },
    { season: 2023, team: null, former: false },
  ],
  records: [record(2, 30, 12), record(1, 20, 21, { ties: 1, seasons: 1 })],
  best: record(2, 12, 2, { season: 2025 }),
  worst: record(1, 3, 11, { season: 2024 }),
  winningRun: { team: 2, season: 2025, games: 7 },
  losingRun: { team: 1, season: 2024, games: 5 },
  firstSeason: 2023,
  lastSeason: 2025,
  myTeam: 1,
  teamNames: { "2": "Little Lambs" },
};

const answer = (status: number, body: unknown = {}) => ({
  status,
  json: () => Promise.resolve(body),
});

const serves =
  (status: number, body: unknown = {}): LeagueFetch =>
  () =>
    Promise.resolve(answer(status, body));

const card = (name: string) => within(screen.getByRole("region", { name }));

describe("the history page", () => {
  it("lists champions newest first, a former manager and an unknown year", () => {
    render(<HistoryView data={DATA} platform="sleeper" />);
    const rows = card("Champions").getAllByRole("listitem");
    expect(rows.map((row) => row.textContent)).toEqual([
      expect.stringMatching(/2025.*Little Lambs/),
      "2024 A former manager",
      "2023 Not known",
    ]);
  });

  it("says which seasons the table counts and marks your own row", () => {
    render(<HistoryView data={DATA} platform="sleeper" />);
    const all = card("All-time");
    expect(
      all.getByText("Regular seasons 2023 to 2025, managers still in the league."),
    ).toBeTruthy();
    const [first, mine] = all.getAllByRole("listitem");
    expect(first?.textContent).toContain("30-12");
    expect(first?.hasAttribute("data-mine")).toBe(false);
    expect(mine?.hasAttribute("data-mine")).toBe(true);
    expect(mine?.textContent).toContain("(you)");
    expect(mine?.textContent).toContain("20-21-1");
    expect(mine?.textContent).toContain("1 season, 101.3 a game");
  });

  it("tells the best, the worst and the longest runs in a sentence each", () => {
    render(<HistoryView data={DATA} platform="sleeper" />);
    const marks = card("For the record");
    expect(
      marks.getByText("Little Lambs went 12-2 in 2025, scoring 101.3 points a game."),
    ).toBeTruthy();
    expect(marks.getByText(/went 3-11 in 2024/)).toBeTruthy();
    expect(marks.getByText("Little Lambs won 7 in a row in 2025.")).toBeTruthy();
    expect(marks.getByText(/lost 5 in a row in 2024\./)).toBeTruthy();
  });

  it("leaves out what the games can't show", () => {
    const bare = { ...DATA, best: null, worst: null, winningRun: null, champions: [] };
    render(<HistoryView data={bare} platform="sleeper" />);
    expect(card("For the record").queryByText("Best season")).toBeNull();
    expect(card("For the record").getByText("Longest losing run")).toBeTruthy();
    expect(screen.getByText("No season of this league has finished yet.")).toBeTruthy();
  });

  it("says when an ESPN champion will appear", () => {
    render(<HistoryView data={{ ...DATA, champions: [] }} platform="espn" />);
    expect(card("Champions").getByText(/No champion yet/)).toBeTruthy();
    expect(card("Champions").queryByRole("list")).toBeNull();
  });

  it("names an ESPN champion as the team was called, and says since when once", () => {
    const champions = [
      { season: 2027, team: 1, former: false, name: "Old Name" },
      { season: 2026, team: 2, former: false, name: "Little Lambs" },
    ];
    render(<HistoryView data={{ ...DATA, champions }} platform="espn" />);
    const [newest, first] = card("Champions").getAllByRole("listitem");
    expect(newest?.textContent).toContain("Old Name");
    expect(newest?.textContent).not.toContain("(you)");
    expect(first?.textContent).toContain("Little Lambs");
    expect(
      card("Champions").getByText("Known since 2026. Earlier winners aren't listed."),
    ).toBeTruthy();
  });

  it("shows a champion in a league's first season", () => {
    const champions = [{ season: 2026, team: 2, former: false, name: "Little Lambs" }];
    const first = { ...DATA, champions, firstSeason: 2026, lastSeason: 2026 };
    render(<HistoryView data={first} platform="espn" />);
    expect(card("Champions").getByText("Little Lambs")).toBeTruthy();
  });

  it("waits for a second season", () => {
    const one = { ...DATA, champions: [], firstSeason: 2025, lastSeason: 2025 };
    expect(seasonsIn(one)).toBe(1);
    render(<HistoryView data={one} platform="sleeper" />);
    expect(screen.getByRole("heading", { name: "This page needs a second season." })).toBeTruthy();
    expect(screen.queryByRole("list")).toBeNull();
  });

  it("draws a team name as text, not as markup", () => {
    const rude = { ...DATA, teamNames: { "2": "<img src=x onerror=alert(1)>" } };
    render(<HistoryView data={rude} platform="sleeper" />);
    expect(document.querySelector("img[src=x]")).toBeNull();
    expect(screen.getAllByText("<img src=x onerror=alert(1)>").length).toBeGreaterThan(0);
  });
});

describe("loadHistory", () => {
  it("asks the right route for each platform", async () => {
    const urls: string[] = [];
    const fetch: LeagueFetch = (url) => {
      urls.push(url);
      return Promise.resolve(answer(200, DATA));
    };
    await loadHistory(fetch, "https://example.test", TOKEN, "sleeper", "77", "me");
    await loadHistory(fetch, "https://example.test", TOKEN, "espn", "5");
    expect(urls).toEqual([
      "https://example.test/api/v1/sleeper/leagues/77/history?user=me",
      "https://example.test/api/v1/espn/leagues/5/history",
    ]);
  });

  it("turns each failure into a message", async () => {
    const run = (status: number, body?: unknown) =>
      loadHistory(serves(status, body), "https://example.test", TOKEN, "espn", "5");
    expect(await run(401)).toMatchObject({ kind: "needs-key" });
    expect(await run(404)).toMatchObject({ kind: "problem" });
    expect(await run(409)).toMatchObject({ message: expect.stringMatching(/played/) });
    expect(await run(200, { nope: 1 })).toMatchObject({ kind: "problem" });
    expect(looksLikeHistory(null)).toBe(false);
  });
});

/** Keeps what the page saves. */
class Store {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

describe("the History tab", () => {
  const open = async (fetch: LeagueFetch, store = new Store()) => {
    saveChoice(store, { leagueId: LEAGUE, username: "someone" });
    render(
      <LeagueApp serverUrl="https://example.test" storage={store} fetch={fetch} now={() => 0} />,
    );
    await openTab("League history");
  };

  it("is opened from More and reads its own route", async () => {
    const urls: string[] = [];
    await open((url) => {
      urls.push(url);
      return Promise.resolve(answer(200, DATA));
    });
    await waitFor(() => expect(screen.getByRole("region", { name: "All-time" })).toBeTruthy());
    expect(urls.some((u) => u.includes(`/sleeper/leagues/${LEAGUE}/history?user=`))).toBe(true);
  });

  it("remembers a league with no season behind it, before its first week", async () => {
    const none = { detail: "No game of this league has been played yet." };
    const store = new Store();
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    const fetch: LeagueFetch = (url) =>
      Promise.resolve(url.includes("/history") ? answer(409, none) : answer(404));
    await open(fetch, store);
    const whose = { platform: "sleeper", leagueId: LEAGUE, username: "someone" } as const;
    await waitFor(() =>
      expect(linesNow({ storage: store, token: TOKEN, ...whose }, 0).history).toBe(ONE_SEASON),
    );
  });

  it("offers to try again when the server can't answer", async () => {
    await open((url) =>
      Promise.resolve(url.includes("/history") ? answer(500) : answer(200, DATA)),
    );
    await waitFor(() => expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy());
  });
});

describe("the What's new line", () => {
  it("opens the page", () => {
    const line = WHATS_NEW.find((entry) => entry.title === "Your league's history");
    expect(parseDeepLink(line?.href.split("/app/league/")[1] ?? "")?.tab).toBe("league-history");
  });
});
