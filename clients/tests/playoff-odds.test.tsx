import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { PlayoffOdds as Odds } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import { LeagueApp } from "../src/league/LeagueApp";
import { loadPicked, PlayoffOdds, savePicked } from "../src/league/PlayoffOdds";
import {
  rememberEspnLeagues,
  saveChoice,
  savePlatform,
  type LeagueFetch,
} from "../src/league/load";
import {
  CHART,
  chartSummary,
  labelRows,
  pathOf,
  percent,
  swingText,
  xAt,
  yAt,
} from "../src/league/oddsChart";
import { loadPlayoffOdds, looksLikeOdds } from "../src/league/oddsLoad";

afterEach(cleanup);

const TOKEN = "league-token-0123456789";

function markSeen(
  store: { getItem(k: string): string | null; setItem(k: string, v: string): void },
  token: string,
): void {
  rememberEspnLeagues(store, { kind: "ok", leagues: [{ id: "1" } as never] }, token);
}
const LEAGUE = "1180208371531350016";

const ODDS: Odds = {
  weeks: [1, 2, 3],
  playoffTeams: 2,
  regularWeeks: 14,
  inSeason: true,
  mine: 2,
  teamNames: {},
  readAt: "2026-12-16T03:00:00Z",
  teams: [
    { team: 1, playoffs: [0.5, 0.7, 0.9], title: [0.25, 0.3, 0.45] },
    { team: 2, playoffs: [0.5, 0.2, 0.15], title: [0.25, 0.1, 0.05] },
    { team: 3, playoffs: [0.5, 0.6, 0.55], title: [0.25, 0.3, 0.3] },
    { team: 4, playoffs: [0.5, 0.5, 0.4], title: [0.25, 0.3, 0.2] },
  ],
  swings: [{ team: 2, week: 2, change: -0.3 }],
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

describe("playoff odds chart helpers", () => {
  it("places weeks and chances on the chart", () => {
    expect(xAt(0, 3)).toBeLessThan(xAt(1, 3));
    expect(xAt(0, 1)).toBe(xAt(0, 1));
    expect(yAt(1)).toBeLessThan(yAt(0));
    expect(yAt(2)).toBe(yAt(1));
    expect(pathOf([0.5, 1]).startsWith("M")).toBe(true);
    expect(pathOf([0.5, 1])).toContain(" L");
  });

  it("writes chances people can read", () => {
    expect(percent(0)).toBe("0%");
    expect(percent(0.004)).toBe("<1%");
    expect(percent(0.996)).toBe(">99%");
    expect(percent(1)).toBe("100%");
    expect(percent(0.426)).toBe("43%");
  });

  it("describes a swing week", () => {
    expect(swingText(ODDS, { team: 2, week: 2, change: -0.3 })).toBe(
      "Team 2 (you): playoff odds down 30 points in week 2 (50% to 20%)",
    );
    expect(swingText(ODDS, { team: 9, week: 2, change: 0.1 })).toBe(
      "Team 9: playoff odds up 10 points in week 2",
    );
  });

  it("names the teams in a swing and the summary, and marks yours", () => {
    const named = { ...ODDS, teamNames: { "1": "Little Lambs", "2": "Gridiron Gurus" } };
    expect(swingText(named, { team: 2, week: 2, change: -0.3 })).toBe(
      "Gridiron Gurus (you): playoff odds down 30 points in week 2 (50% to 20%)",
    );
    expect(swingText(named, { team: 3, week: 2, change: 0.1 })).toBe(
      "Team 3: playoff odds up 10 points in week 2 (50% to 60%)",
    );
    expect(chartSummary(named, "playoffs")).toContain("Highest now: Little Lambs at 90%");
  });

  it("keeps end labels apart", () => {
    const rows = labelRows(ODDS.teams, "playoffs");
    const ys = [...rows.values()].sort((a, b) => a - b);
    for (let i = 1; i < ys.length; i++) expect(ys[i]! - ys[i - 1]!).toBeGreaterThanOrEqual(13);
    const sunk = ODDS.teams.map((t) => ({ ...t, playoffs: [0] }));
    const low = [...labelRows(sunk, "playoffs").values()];
    expect(Math.max(...low)).toBeLessThanOrEqual(CHART.height - 6);
  });

  it("summarises the chart for screen readers", () => {
    expect(chartSummary(ODDS, "playoffs")).toContain("Team 1 at 90%");
    expect(chartSummary(ODDS, "title")).toContain("title chances");
    expect(chartSummary({ ...ODDS, teams: [] }, "title")).not.toContain("Highest");
  });
});

describe("loading playoff odds", () => {
  it("asks the route with the username and the key", async () => {
    const seen: string[] = [];
    const fetchFn: LeagueFetch = (url, init) => {
      seen.push(`${url} ${init.headers.Authorization}`);
      return Promise.resolve(answer(200, ODDS));
    };
    const sleeper = { platform: "sleeper" as const, leagueId: LEAGUE, username: "alice" };
    const loaded = await loadPlayoffOdds(fetchFn, "https://x.test", TOKEN, sleeper);
    expect(loaded.kind).toBe("ok");
    expect(seen[0]).toBe(
      `https://x.test/api/v1/sleeper/leagues/${LEAGUE}/playoff-odds?user=alice Bearer ${TOKEN}`,
    );
    await loadPlayoffOdds(fetchFn, "https://x.test", TOKEN, { ...sleeper, username: "" });
    expect(seen[1]).toContain("/playoff-odds Bearer");
    await loadPlayoffOdds(fetchFn, "https://x.test", TOKEN, { ...sleeper, platform: "espn" });
    expect(seen[2]).toBe(
      `https://x.test/api/v1/espn/leagues/${LEAGUE}/playoff-odds Bearer ${TOKEN}`,
    );
  });

  it("explains each kind of failure", async () => {
    const at = (status: number, body: unknown = {}) =>
      loadPlayoffOdds(() => Promise.resolve(answer(status, body)), "https://x.test", TOKEN, {
        platform: "sleeper",
        leagueId: LEAGUE,
        username: "a",
      });
    expect(await at(409)).toEqual({
      kind: "problem",
      message: "No regular-season week of this league has been played yet.",
    });
    expect((await at(404)).kind).toBe("problem");
    expect((await at(401)).kind).toBe("needs-key");
    expect(await at(200, { nope: 1 })).toEqual({
      kind: "problem",
      message: "The server's answer wasn't what this page expects.",
    });
    expect(looksLikeOdds(null)).toBe(false);
  });
});

describe("the playoff odds view", () => {
  const ok: LeagueFetch = () => Promise.resolve(answer(200, ODDS));
  const view = (fetchFn: LeagueFetch, storage: TextStore = new Store()) =>
    render(
      <PlayoffOdds
        serverUrl="https://x.test"
        fetch={fetchFn}
        token={TOKEN}
        platform="sleeper"
        storage={storage}
        leagueId={LEAGUE}
        username="a"
      />,
    );

  it("draws a line per team, marks yours, and rings the swing week", async () => {
    const { container } = view(ok);
    await screen.findByText("Playoff chances, week by week");
    expect(container.querySelectorAll(".otl-line")).toHaveLength(4);
    expect(container.querySelectorAll(".otl-mine circle:not(.otl-swing)")).toHaveLength(3);
    expect(container.querySelectorAll(".otl-swing")).toHaveLength(1);
    expect(screen.getByRole("img").getAttribute("aria-label")).toContain("Team 1 at 90%");
    expect(
      screen.getByText("Team 2 (you): playoff odds down 30 points in week 2 (50% to 20%)"),
    ).toBeTruthy();
    expect(screen.getByRole("button", { name: "Team 2 (you)" })).toBeTruthy();
  });

  it("uses the names managers gave their teams, as text, and marks yours", async () => {
    const named = {
      ...ODDS,
      teamNames: { "1": "Little Lambs", "2": "<b>Gurus</b> 🏈", "4": "x".repeat(40) },
    };
    const { container } = view(() => Promise.resolve(answer(200, named)));
    await screen.findByText("Playoff chances, week by week");
    expect(screen.getByRole("button", { name: "Little Lambs" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "<b>Gurus</b> 🏈 (you)" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Team 3" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "x".repeat(40) })).toBeTruthy();
    expect(screen.getByRole("rowheader", { name: "Little Lambs" })).toBeTruthy();
    expect(
      screen.getByText("<b>Gurus</b> 🏈 (you): playoff odds down 30 points in week 2 (50% to 20%)"),
    ).toBeTruthy();
    expect(container.querySelector("b")).toBeNull(); // text, never markup
    expect(container.querySelector("title")?.textContent).toBe("Little Lambs");
  });

  it("opens an answer with no names, as an older server sends it", async () => {
    const old = JSON.parse(JSON.stringify(ODDS)) as Record<string, unknown>;
    delete old.teamNames;
    view(() => Promise.resolve(answer(200, old)));
    expect(await screen.findByRole("button", { name: "Team 2 (you)" })).toBeTruthy();
  });

  it("switches to title odds and highlights a picked team", async () => {
    const { container } = view(ok);
    await screen.findByText("Playoff chances, week by week");
    fireEvent.click(screen.getByRole("button", { name: "Title" }));
    expect(screen.getByText("Title chances, week by week")).toBeTruthy();
    expect(container.querySelectorAll(".otl-swing")).toHaveLength(0);
    const team3 = screen.getByRole("button", { name: "Team 3" });
    fireEvent.click(team3);
    expect(team3.getAttribute("aria-pressed")).toBe("true");
    expect(container.querySelectorAll(".otl-picked rect")).toHaveLength(3);
    fireEvent.click(team3);
    expect(container.querySelectorAll(".otl-picked")).toHaveLength(0);
  });

  it("remembers the picked team for the league", async () => {
    const store = new Store();
    view(ok, store);
    fireEvent.click(await screen.findByRole("button", { name: "Team 4" }));
    expect(loadPicked(store, LEAGUE)).toBe(4);
    cleanup();
    const { container } = view(ok, store);
    await screen.findByText("Playoff chances, week by week");
    expect(container.querySelectorAll(".otl-picked rect")).toHaveLength(3);
    fireEvent.click(screen.getByRole("button", { name: "Team 4" }));
    expect(loadPicked(store, LEAGUE)).toBeNull();
    savePicked(store, "other", 2);
    expect(loadPicked(store, "other")).toBe(2);
    store.setItem("ontheclock.league.odds-team.v1", "not json");
    expect(loadPicked(store, LEAGUE)).toBeNull();
    savePicked(store, LEAGUE, 1);
    expect(loadPicked(store, LEAGUE)).toBe(1);
    store.setItem("ontheclock.league.odds-team.v1", "7");
    savePicked(store, LEAGUE, 3);
    expect(loadPicked(store, LEAGUE)).toBe(3);
  });

  it("gives the same numbers as a table", async () => {
    view(ok);
    await screen.findByText("Show as a table");
    const rows = screen.getAllByRole("row");
    expect(rows).toHaveLength(5);
    expect(rows[2]?.textContent).toContain("Team 2 (you)");
    expect(rows[1]?.textContent).toContain("90%");
  });

  it("shows a problem with a retry, and asks for the key", async () => {
    let calls = 0;
    const flaky: LeagueFetch = () => {
      calls += 1;
      return Promise.resolve(calls === 1 ? answer(503) : answer(200, ODDS));
    };
    view(flaky);
    fireEvent.click(await screen.findByRole("button", { name: "Try again" }));
    await screen.findByText("Playoff chances, week by week");
    cleanup();
    view(() => Promise.resolve(answer(401)));
    await screen.findByLabelText("Access key");
  });

  it("draws one played week in the middle and leaves out swings when none", async () => {
    const one: Odds = {
      ...ODDS,
      weeks: [1],
      swings: [],
      inSeason: false,
      mine: null,
      teams: ODDS.teams.map((t) => ({ ...t, playoffs: [0.5], title: [0.25] })),
    };
    view(() => Promise.resolve(answer(200, one)));
    await screen.findByText("Playoff chances, week by week");
    expect(screen.queryByText(/Swing weeks/)).toBeNull();
  });
});

describe("the league page's playoff odds tab", () => {
  const app = (store: Store, fetchFn: LeagueFetch) =>
    render(<LeagueApp serverUrl="https://x.test" storage={store} fetch={fetchFn} now={() => 0} />);

  it("needs a Sleeper league, then shows the chart", async () => {
    const store = new Store();
    app(store, () => Promise.resolve(answer(200, ODDS)));
    fireEvent.click(screen.getByRole("button", { name: "Playoff odds" }));
    expect(screen.getByLabelText("Your Sleeper username")).toBeTruthy(); // the chooser, in place
    cleanup();
    saveChoice(store, { leagueId: LEAGUE, username: "alice", name: "Alice's league" });
    app(store, () => Promise.resolve(answer(200, ODDS)));
    fireEvent.click(screen.getByRole("button", { name: "Playoff odds" }));
    await waitFor(() => expect(screen.getByText("Playoff chances, week by week")).toBeTruthy());
  });

  it("shows the ESPN league the extension sent", async () => {
    const store = new Store();
    savePlatform(store, "espn");
    const seen: string[] = [];
    const fetchFn: LeagueFetch = (url) => {
      seen.push(url);
      if (url.endsWith("/api/v1/espn/leagues")) {
        return Promise.resolve(
          answer(200, [{ leagueId: "555111", season: 2026, readAt: "2026-12-16T00:00:00Z" }]),
        );
      }
      return Promise.resolve(answer(200, { ...ODDS, mine: null }));
    };
    app(store, fetchFn);
    fireEvent.click(screen.getByRole("button", { name: "Playoff odds" }));
    await screen.findByText("Playoff chances, week by week");
    expect(seen).toContain("https://x.test/api/v1/espn/leagues/555111/playoff-odds");
  });

  it("says when no ESPN league was sent yet", async () => {
    const store = new Store();
    savePlatform(store, "espn");
    app(store, () => Promise.resolve(answer(200, [])));
    fireEvent.click(screen.getByRole("button", { name: "Playoff odds" }));
    await screen.findByText("No ESPN league yet: open your league on ESPN with the extension.");
  });

  it("says the visit is old when a league was known before", async () => {
    const store = new Store();
    savePlatform(store, "espn");
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    markSeen(store, TOKEN);
    app(store, () => Promise.resolve(answer(200, [])));
    fireEvent.click(await screen.findByRole("button", { name: "Playoff odds" }));
    await screen.findByText(/Your last ESPN visit is more than a week old/);
  });
});
