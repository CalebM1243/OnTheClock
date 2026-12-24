import { openTab } from "./more-tabs";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { PowerRankings as Power, PowerTeamOut } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import { LeagueApp } from "../src/league/LeagueApp";
import { PowerRankings, RankLine, allPlayRecord, movementText } from "../src/league/PowerRankings";
import { saveChoice, type LeagueFetch } from "../src/league/load";
import { loadPower, looksLikePower } from "../src/league/power-load";

afterEach(cleanup);

const TOKEN = "league-token-0123456789";
const LEAGUE = "1180208371531350016";

function team(over: Partial<PowerTeamOut>): PowerTeamOut {
  return {
    team: 1,
    name: "Team 1",
    rank: 1,
    previousRank: 1,
    movement: 0,
    rating: 0.7,
    allPlayWins: 7,
    allPlayGames: 10,
    averagePoints: 120.4,
    recentPoints: 130.1,
    streak: 2,
    history: [2, 1],
    blurb: "Still on top.",
    ...over,
  };
}

const POWER: Power = {
  week: 9,
  leagueAveragePoints: 110.2,
  leagueRecentPoints: 112,
  includesPlayoffs: false,
  readAt: null,
  teams: [
    team({ name: "Ann's Aces", blurb: "Still on top at 120.4 points a game." }),
    team({ team: 2, name: "Bo", rank: 2, previousRank: 5, movement: 3, history: [5, 2] }),
    team({ team: 3, name: "Team 3", rank: 3, previousRank: 2, movement: -1, history: [3] }),
  ],
};

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

function answer(status: number, body: unknown = {}) {
  return { status, json: () => Promise.resolve(body) };
}

describe("power rankings", () => {
  it("asks the right route for each platform, with the key", async () => {
    const urls: string[] = [];
    const fetch: LeagueFetch = (url, init) => {
      urls.push(`${url} ${init.headers.Authorization}`);
      return Promise.resolve(answer(200, POWER));
    };
    const base = "https://example.test";
    expect((await loadPower(fetch, base, TOKEN, "sleeper", LEAGUE)).kind).toBe("ok");
    expect((await loadPower(fetch, base, TOKEN, "espn", "555")).kind).toBe("ok");
    expect(urls).toEqual([
      `${base}/api/v1/sleeper/leagues/${LEAGUE}/power Bearer ${TOKEN}`,
      `${base}/api/v1/espn/leagues/555/power Bearer ${TOKEN}`,
    ]);
  });

  it("explains each way it can fail", async () => {
    const base = "https://example.test";
    const give =
      (status: number, body: unknown = {}): LeagueFetch =>
      () =>
        Promise.resolve(answer(status, body));
    const read = (status: number, body?: unknown) =>
      loadPower(give(status, body), base, TOKEN, "sleeper", LEAGUE);
    expect(await read(401)).toMatchObject({ kind: "needs-key" });
    expect(await read(409)).toMatchObject({ kind: "problem", message: /played yet/ });
    expect(await read(404)).toMatchObject({ kind: "problem" });
    expect(await loadPower(give(404), base, TOKEN, "espn", "555")).toMatchObject({
      kind: "problem",
      message: /season history from ESPN/,
    });
    expect(await read(200, { week: 1, teams: [{ rank: 1 }] })).toMatchObject({
      kind: "problem",
    });
    const offline: LeagueFetch = () => Promise.reject(new Error("offline"));
    expect(await loadPower(offline, base, TOKEN, "sleeper", LEAGUE)).toMatchObject({
      kind: "problem",
    });
    expect(looksLikePower(POWER)).toBe(true);
    expect(looksLikePower(null)).toBe(false);
  });

  it("lists every team in order with its move, blurb and stats", async () => {
    const fetch: LeagueFetch = () => Promise.resolve(answer(200, POWER));
    render(
      <PowerRankings
        serverUrl="https://example.test"
        fetch={fetch}
        token={TOKEN}
        platform="sleeper"
        leagueId={LEAGUE}
      />,
    );
    expect(await screen.findByText("Power rankings after week 9")).toBeTruthy();
    const rows = screen.getAllByRole("listitem");
    expect(rows.map((r) => r.querySelector("strong")?.textContent)).toEqual([
      "Ann's Aces",
      "Bo",
      "Team 3",
    ]);
    expect(rows.map((r) => r.querySelector(".otl-place")?.textContent?.[0])).toEqual([
      "1",
      "2",
      "3",
    ]);
    expect(screen.getByText("Still on top at 120.4 points a game.")).toBeTruthy();
    expect(screen.getByText("up 3 places")).toBeTruthy();
    expect(screen.getByText("down 1 place")).toBeTruthy();
    expect(screen.getAllByText(/7-3 against everyone/)).toHaveLength(3);
    expect(screen.getByRole("img", { name: "Rank by week: 5, 2" })).toBeTruthy();
  });

  it("says when the ranking includes playoff weeks, and only then", async () => {
    for (const [includesPlayoffs, shown] of [
      [true, true],
      [false, false],
      [undefined, false],
    ] as const) {
      const fetch: LeagueFetch = () => Promise.resolve(answer(200, { ...POWER, includesPlayoffs }));
      render(
        <PowerRankings
          serverUrl="https://example.test"
          fetch={fetch}
          token={TOKEN}
          platform="espn"
          leagueId="11111111"
        />,
      );
      await screen.findByText("Power rankings after week 9");
      expect(screen.queryByText(/Includes playoff weeks\./) !== null).toBe(shown);
      cleanup();
    }
  });

  it("offers a retry after a problem", async () => {
    let calls = 0;
    const fetch: LeagueFetch = () => {
      calls += 1;
      return Promise.resolve(calls === 1 ? answer(500) : answer(200, POWER));
    };
    render(
      <PowerRankings
        serverUrl="https://example.test"
        fetch={fetch}
        token={TOKEN}
        platform="sleeper"
        leagueId={LEAGUE}
      />,
    );
    fireEvent.click(await screen.findByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Power rankings after week 9")).toBeTruthy();
  });

  it("words movement and all-play records", () => {
    expect(movementText(2, 4)).toEqual({ glyph: "▲ 2", words: "up 2 places", tone: "up" });
    expect(movementText(-1, 1)).toEqual({ glyph: "▼ 1", words: "down 1 place", tone: "down" });
    expect(movementText(0, 3).words).toBe("no change");
    expect(movementText(0, null).words).toBe("first week ranked");
    expect(allPlayRecord(team({ allPlayWins: 6.5, allPlayGames: 11 }))).toBe("6.5-4.5");
  });

  it("draws no line for a single week", () => {
    const { container } = render(<RankLine history={[1]} teams={10} />);
    expect(container.querySelector("svg")).toBeNull();
  });

  it("is a tab of the league page, using the league picked on the waivers tab", async () => {
    const store = new Store();
    saveChoice(store, { leagueId: LEAGUE, username: "someone" });
    const urls: string[] = [];
    const fetch: LeagueFetch = (url) => {
      urls.push(url);
      return Promise.resolve(answer(200, POWER));
    };
    render(
      <LeagueApp serverUrl="https://example.test" storage={store} fetch={fetch} now={() => 0} />,
    );
    openTab("Power rankings");
    await waitFor(() => expect(screen.getByText("Power rankings after week 9")).toBeTruthy());
    expect(urls.some((u) => u.endsWith(`/sleeper/leagues/${LEAGUE}/power`))).toBe(true);
  });
});

describe("power rankings after one or two weeks", () => {
  async function stats(history: number[]): Promise<string> {
    const body = { ...POWER, teams: [team({ history })] };
    render(
      <PowerRankings
        serverUrl="https://example.test"
        fetch={() => Promise.resolve(answer(200, body))}
        token={TOKEN}
        platform="sleeper"
        leagueId={LEAGUE}
      />,
    );
    await screen.findByText(/against everyone/);
    return document.querySelector(".otl-power-stats")?.textContent ?? "";
  }

  it("leaves out last 3 until three weeks are in", async () => {
    expect(await stats([1])).not.toContain("last 3");
    cleanup();
    expect(await stats([1, 1])).not.toContain("last 3");
    cleanup();
    expect(await stats([1, 1, 1])).toContain("last 3: 130.1");
  });
});
