import { openTab } from "./more-tabs";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { PowerRankings as Power, PowerTeamOut } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import { LeagueApp } from "../src/league/LeagueApp";
import {
  PowerRankings,
  RankLine,
  allPlayRecord,
  callouts,
  movementText,
  withoutAverage,
  PlaceChart,
} from "../src/league/PowerRankings";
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
    expect(
      await screen.findByRole("heading", { name: "Power rankings after week 9" }),
    ).toBeTruthy();
    const rows = screen.getAllByRole("listitem");
    expect(rows.map((r) => r.querySelector(".otl-team-name")?.textContent)).toEqual([
      "Ann's Aces",
      "Bo",
      "Team 3",
    ]);
    expect(rows.map((r) => r.querySelector(".otl-place")?.textContent?.[0])).toEqual([
      "1",
      "2",
      "3",
    ]);
    expect(rows[0]?.textContent).toContain("Still on top.");
    expect(screen.getByText("up 3 places")).toBeTruthy();
    expect(screen.getByText("down 1 place")).toBeTruthy();
    expect(rows.filter((r) => r.textContent.includes("7-3 against everyone"))).toHaveLength(3);
    expect(screen.getByRole("img", { name: "Rank by week: 5, 2" })).toBeTruthy();
  });

  const shown = (power: Power): void => {
    render(
      <PowerRankings
        serverUrl="https://example.test"
        fetch={() => Promise.resolve(answer(200, power))}
        token={TOKEN}
        platform="sleeper"
        leagueId={LEAGUE}
      />,
    );
  };

  it("keeps three sentences in view and opens any other row's with a tap", async () => {
    const four = team({ team: 4, name: "Dee", rank: 4, previousRank: 4, blurb: "Holds at 4." });
    shown({ ...POWER, teams: [...POWER.teams, four] });
    const row = await screen.findByRole("button", { name: "Dee" });
    expect(document.querySelectorAll(".otl-power-blurb")).toHaveLength(3);
    expect(row.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(row);
    expect(screen.getByText("Holds steady at 4.")).toBeTruthy();
    expect(row.getAttribute("aria-expanded")).toBe("true");
    fireEvent.click(row);
    expect(screen.queryByText("Holds steady at 4.")).toBeNull();
    expect(screen.getAllByRole("button", { name: /Dee|Bo|Ann|Team 3/ })).toHaveLength(1);
  });

  it("calls out the leader, the biggest climb and the biggest fall", () => {
    const at = (rank: number, movement: number, previousRank: number | null = rank + movement) =>
      team({ team: rank * 10, rank, movement, previousRank });
    expect([...callouts([at(1, 0), at(2, 2), at(3, -1), at(4, 2), at(5, -3)])]).toEqual([
      10, 20, 50,
    ]);
    expect([...callouts([at(1, 1), at(2, -1), at(3, -1)])]).toEqual([10, 20]);
    expect([...callouts([at(1, 0), at(2, 0)])]).toEqual([10]);
    expect([...callouts([at(1, 0, null), at(2, 0, null)])]).toEqual([10]);
    expect([...callouts([])]).toEqual([]);
  });

  const eight = Array.from({ length: 8 }, (_, i) =>
    team({ team: i + 1, name: `T${i + 1}`, rank: i + 1, previousRank: i + 1 }),
  );

  it("leads with your own place, wherever your row is", async () => {
    for (const rank of [1, 6]) {
      shown({ ...POWER, teams: eight, myTeam: rank });
      const yours = (await screen.findByText("Your place")).closest(".otl-yours");
      expect(yours?.querySelector(".otl-yours-place > strong")?.textContent).toBe(
        rank === 1 ? "1st" : "6th",
      );
      expect(yours?.textContent).toContain("no change");
      expect(yours?.textContent).toContain("7-3 vs all");
      expect(yours?.textContent).toContain("120.4 points a game");
      expect(yours?.textContent).toContain("110.2 league average");
      // The leader is a row like the others then.
      expect(document.querySelectorAll("ol .ots-team-l")).toHaveLength(0);
      cleanup();
    }
  });

  it("leaves the lead to the first team while nobody is known to be you", async () => {
    shown({ ...POWER, teams: eight });
    await screen.findByText("T1");
    expect(screen.queryByText("Your place")).toBeNull();
    expect(document.querySelectorAll("ol .ots-team-l")).toHaveLength(1);
  });

  it("draws your place by week from the second week on", () => {
    const chart = (history: number[]) =>
      render(<PlaceChart history={history} teams={12} week={9} />).container;
    expect(chart([4]).querySelector("svg")).toBeNull();
    const three = chart([4, 1, 12]);
    expect(three.querySelector("svg")?.getAttribute("aria-label")).toBe(
      "Your place by week: 4th, 1st, 12th",
    );
    expect(three.querySelectorAll("circle")).toHaveLength(3);
    expect(three.querySelector("figcaption")?.textContent).toBe("Week 7Week 9");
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
      await screen.findByRole("heading", { name: "Power rankings after week 9" });
      // An upright phone hides the page's name, which the way back has just said.
      expect(document.querySelector(".otl-again")?.textContent).toBe("Power rankings ");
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
    expect(
      await screen.findByRole("heading", { name: "Power rankings after week 9" }),
    ).toBeTruthy();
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
    await openTab("Power rankings");
    await waitFor(() =>
      expect(screen.getByRole("heading", { name: "Power rankings after week 9" })).toBeTruthy(),
    );
    expect(urls.some((u) => u.includes(`/sleeper/leagues/${LEAGUE}/power?user=`))).toBe(true);
  });
});

describe("a team's sentence", () => {
  it("leaves out the points a game, which stand beside it", () => {
    expect(
      withoutAverage(
        "Still on top at 120.4 points a game, 3.0 points a week above average over the last 3 weeks.",
      ),
    ).toBe("Still on top, 3.0 points a week above average over the last 3 weeks.");
    expect(
      withoutAverage(
        "Holds at 98.0 points a game, right at the league average over the last 2 weeks.",
      ),
    ).toBe("Holds steady, right at the league average over the last 2 weeks.");
    expect(withoutAverage("First at 120.4 points, 9.1 above the league average in week 1.")).toBe(
      "First at 120.4 points, 9.1 above the league average in week 1.",
    );
  });
});
