import { openTab } from "./more-tabs";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import type { BracketOut, BracketTeamOut, PlayoffOdds as Odds } from "../src/core/api.gen";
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
  chanceWords,
  labelRows,
  ownChance,
  pathOf,
  percent,
  swingText,
  xAt,
  yAt,
} from "../src/league/oddsChart";
import { loadPlayoffOdds, looksLikeOdds } from "../src/league/oddsLoad";
import { leagueCode } from "./league-code";

beforeAll(leagueCode);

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
    { team: 1, playoffs: [0.5, 0.7, 0.9], title: [0.25, 0.3, 0.45], places: [] },
    { team: 2, playoffs: [0.5, 0.2, 0.15], title: [0.25, 0.1, 0.05], places: [] },
    { team: 3, playoffs: [0.5, 0.6, 0.55], title: [0.25, 0.3, 0.3], places: [] },
    { team: 4, playoffs: [0.5, 0.5, 0.4], title: [0.25, 0.3, 0.2], places: [] },
  ],
  swings: [{ team: 2, week: 2, change: -0.3 }],
  bracket: null,
  ahead: [],
  medianGame: false,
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
    expect(percent(0)).toBe("<1%");
    expect(percent(0, true)).toBe("0%");
    expect(percent(1)).toBe(">99%");
    expect(percent(1, true)).toBe("100%");
    expect(percent(0.996, true)).toBe(">99%");
    expect(percent(0.004)).toBe("<1%");
    expect(percent(0.996)).toBe(">99%");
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

describe("your own chance", () => {
  const WEEKS5 = [1, 2, 3, 4, 5];
  it("says a chance in words, and 'made it' or 'missed' only when the season is over", () => {
    expect(chanceWords(0.294, false)).toBe("29%");
    expect(chanceWords(0, false)).toBe("under 1%");
    expect(chanceWords(0.004, false)).toBe("under 1%");
    expect(chanceWords(1, false)).toBe("over 99%");
    expect(chanceWords(0.996, false)).toBe("over 99%");
    expect(chanceWords(0.007, false)).toBe("under 1%");
    expect(chanceWords(0.012, false)).toBe("1%");
    expect(chanceWords(0, true)).toBe("Missed");
    expect(chanceWords(1, true)).toBe("Made it");
    // a finished season whose number is not exactly 0 or 1 is not called settled
    expect(chanceWords(0.998, true)).toBe("over 99%");
    expect(chanceWords(0.5, true)).toBe("50%");
  });

  it("says the same as last week when both sides read under 1% or over 99%", () => {
    const at = (curve: number[]) =>
      ownChance(
        { ...ODDS, mine: 3, teams: ODDS.teams.map((t) => ({ ...t, playoffs: curve })) },
        "playoffs",
        null,
      );
    expect(at([0.006, 0.004])?.detail.startsWith("Same as last week (under 1%).")).toBe(true);
    expect(at([0.996, 0.993])?.detail.startsWith("Same as last week (over 99%).")).toBe(true);
  });

  it("gives the last value of the curve, the move since last week and the cut-off", () => {
    const own = ownChance(ODDS, "playoffs", null);
    expect(own?.team).toBe(2);
    expect(own?.big).toBe("15%");
    expect(own?.about).toBe("to make the playoffs, after week 3");
    expect(own?.detail).toBe("Down from 20% last week. 2 of 4 make it. Title: 5%.");
    expect(own?.spoken).toContain("Your chance");
    const title = ownChance(ODDS, "title", null);
    expect(title?.big).toBe("5%");
    expect(title?.about).toBe("to win the title, after week 3");
    expect(title?.detail).toBe("Down from 10% last week. Playoffs: 15%.");
    const up = ownChance({ ...ODDS, mine: 1 }, "playoffs", null);
    expect(up?.detail.startsWith("Up from 70% last week.")).toBe(true);
    const flat = ownChance({ ...ODDS, mine: 4 }, "playoffs", null);
    expect(flat?.detail.startsWith("Down from 50% last week.")).toBe(true);
    const same = ownChance(
      { ...ODDS, mine: 3, teams: ODDS.teams.map((t) => ({ ...t, playoffs: [0.5, 0.5, 0.504] })) },
      "playoffs",
      null,
    );
    expect(same?.detail.startsWith("Same as last week (50%).")).toBe(true);
  });

  it("leaves out last week when one week is played", () => {
    const one: Odds = {
      ...ODDS,
      weeks: [1],
      teams: ODDS.teams.map((t) => ({ ...t, playoffs: [0.5], title: [0.25] })),
    };
    expect(ownChance(one, "playoffs", null)?.detail).toBe("2 of 4 make it. Title: 25%.");
  });

  it("falls back to the picked team, and to nothing", () => {
    const noMine = { ...ODDS, mine: null, teamNames: { "3": "Lambs" } };
    expect(ownChance(noMine, "playoffs", null)).toBeNull();
    expect(ownChance(noMine, "playoffs", 99)).toBeNull();
    const picked = ownChance(noMine, "playoffs", 3);
    expect(picked?.big).toBe("55%");
    expect(picked?.about).toBe("Lambs: to make the playoffs, after week 3");
    expect(picked?.spoken).toContain("Chance Lambs");
    // a "mine" the answer has no team for does not count
    expect(ownChance({ ...ODDS, mine: 9 }, "playoffs", null)).toBeNull();
    expect(
      ownChance(
        { ...ODDS, weeks: [], teams: ODDS.teams.map((t) => ({ ...t, playoffs: [] })) },
        "playoffs",
        null,
      ),
    ).toBeNull();
  });

  it("says plainly where the maths is not proof, and where the season is over", () => {
    const sim = (p: number): Odds => ({
      ...ODDS,
      weeks: WEEKS5.slice(0, 3),
      teams: ODDS.teams.map((t) =>
        t.team === 2 ? { ...t, playoffs: [0.4, 0.1, p], title: [0.1, 0.01, p / 10] } : t,
      ),
    });
    expect(ownChance(sim(0), "playoffs", null)?.big).toBe("under 1%");
    expect(ownChance(sim(1), "playoffs", null)?.big).toBe("over 99%");
    const done = (p: number): Odds => ({ ...sim(p), inSeason: false });
    const missed = ownChance(done(0), "playoffs", null);
    expect(missed?.big).toBe("Missed");
    expect(missed?.about).toBe("the playoffs, after week 3");
    expect(missed?.spoken).toContain("missed the playoffs");
    expect(missed?.detail).not.toContain("Title");
    expect(ownChance(done(1), "playoffs", null)?.big).toBe("Made it");
    expect(ownChance(done(1), "playoffs", null)?.spoken).toContain("made the playoffs");
    // the title chance of a finished season is still a chance, not a verdict
    expect(ownChance(done(1), "title", null)?.big).toBe("10%");
    expect(ownChance(done(1), "title", null)?.about).toBe(
      "to win the title, after week 3, before the playoffs started",
    );
    expect(ownChance(done(0.5), "playoffs", null)?.about).toBe(
      "to make the playoffs, after week 3, before the playoffs started",
    );
    expect(ownChance(sim(0.5), "title", null)?.about).toBe("to win the title, after week 3");
    expect(ownChance(done(0.5), "playoffs", null)?.big).toBe("50%");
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
    expect(
      await at(409, { detail: "This league has no playoffs, so there are no playoff odds." }),
    ).toEqual({
      kind: "stale",
      message: "This league has no playoffs, so there are no playoff odds.",
    });
    const said = "Playoff odds are not worked out for leagues with two-week matchups.";
    expect(await at(409, { detail: said })).toEqual({ kind: "stale", message: said });
    expect((await at(404)).kind).toBe("problem");
    expect((await at(401)).kind).toBe("needs-key");
    expect(await at(200, { nope: 1 })).toEqual({
      kind: "problem",
      message: "Something went wrong on our side. Reload the page.",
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
    expect(
      screen.getByRole("button", { name: (n: string) => n.startsWith("Team 2 (you)") }),
    ).toBeTruthy();
  });

  it("uses the names managers gave their teams, as text, and marks yours", async () => {
    const named = {
      ...ODDS,
      teamNames: { "1": "Little Lambs", "2": "<b>Gurus</b> 🏈", "4": "x".repeat(40) },
    };
    const { container } = view(() => Promise.resolve(answer(200, named)));
    await screen.findByText("Playoff chances, week by week");
    expect(
      screen.getByRole("button", { name: (n: string) => n.startsWith("Little Lambs") }),
    ).toBeTruthy();
    expect(
      screen.getByRole("button", { name: (n: string) => n.startsWith("<b>Gurus</b> 🏈 (you)") }),
    ).toBeTruthy();
    expect(screen.getByRole("button", { name: /^Team 3/ })).toBeTruthy();
    expect(
      screen.getByRole("button", { name: (n: string) => n.startsWith("x".repeat(40)) }),
    ).toBeTruthy();
    expect(screen.getByRole("rowheader", { name: "Little Lambs" })).toBeTruthy();
    expect(
      screen.getByText("<b>Gurus</b> 🏈 (you): playoff odds down 30 points in week 2 (50% to 20%)"),
    ).toBeTruthy();
    expect(container.querySelector("b")).toBeNull(); // text, never markup
    expect([...container.querySelectorAll("title")].map((t) => t.textContent)).toContain(
      "Little Lambs",
    );
  });

  it("opens an answer with no names, as an older server sends it", async () => {
    const old = JSON.parse(JSON.stringify(ODDS)) as Record<string, unknown>;
    delete old.teamNames;
    view(() => Promise.resolve(answer(200, old)));
    expect(
      await screen.findByRole("button", { name: (n: string) => n.startsWith("Team 2 (you)") }),
    ).toBeTruthy();
  });

  it("switches to title odds and highlights a picked team", async () => {
    const { container } = view(ok);
    await screen.findByText("Playoff chances, week by week");
    fireEvent.click(screen.getByRole("button", { name: "Title" }));
    expect(screen.getByText("Title chances, week by week")).toBeTruthy();
    expect(container.querySelectorAll(".otl-swing")).toHaveLength(0);
    const team3 = screen.getByRole("button", { name: /^Team 3/ });
    fireEvent.click(team3);
    expect(team3.getAttribute("aria-pressed")).toBe("true");
    expect(container.querySelectorAll(".otl-picked rect")).toHaveLength(3);
    fireEvent.click(team3);
    expect(container.querySelectorAll(".otl-picked")).toHaveLength(0);
  });

  it("remembers the picked team for the league", async () => {
    const store = new Store();
    view(ok, store);
    fireEvent.click(
      await screen.findByRole("button", { name: (n: string) => n.startsWith("Team 4") }),
    );
    expect(loadPicked(store, LEAGUE)).toBe(4);
    cleanup();
    const { container } = view(ok, store);
    await screen.findByText("Playoff chances, week by week");
    expect(container.querySelectorAll(".otl-picked rect")).toHaveLength(3);
    fireEvent.click(screen.getByRole("button", { name: (n: string) => n.startsWith("Team 4") }));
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

  it("states your own chance first, and follows the Playoffs/Title switch", async () => {
    const { container } = view(ok);
    await screen.findByText("Playoff chances, week by week");
    const now = container.querySelector(".otl-now");
    expect(now?.textContent).toContain("15%");
    expect(now?.textContent).toContain("to make the playoffs, after week 3");
    expect(now?.querySelector(".otl-now-move")?.textContent).toBe("▼ Down from 20% last week");
    expect([...(now?.querySelectorAll(".otl-now-fact") ?? [])].map((f) => f.textContent)).toEqual([
      "5% title chance",
      "2 of 4 make the playoffs",
    ]);
    expect(now?.getAttribute("aria-label")).toContain("Down from 20% last week.");
    expect(now?.getAttribute("aria-label")).toContain("Your chance to make the playoffs");
    expect(now?.textContent).toContain("15%");
    // it is above the chart and its buttons, and the explanation is below the chart
    const heading = screen.getAllByRole("heading", { level: 2 })[0] as HTMLElement;
    expect(
      heading.compareDocumentPosition(now as Node) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    const note = container.querySelector(".otl-note") as Element;
    const chart = screen.getByRole("heading", { name: "Playoff chances, week by week" });
    expect(chart.compareDocumentPosition(note) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    // the number equals the last value in the table
    const row = screen.getAllByRole("row")[2] as HTMLElement;
    expect(row.textContent).toContain("15%");
    fireEvent.click(screen.getByRole("button", { name: "Title" }));
    expect(container.querySelector(".otl-now-num")?.textContent).toBe("5%");
    expect(container.querySelector(".otl-now")?.textContent).toContain("to win the title");
  });

  it("asks to pick a team when yours isn't known, then follows the pick", async () => {
    const noMine = { ...ODDS, mine: null };
    const { container } = view(() => Promise.resolve(answer(200, noMine)));
    await screen.findByText("Pick your team below to see its chance.");
    fireEvent.click(screen.getByRole("button", { name: /^Team 3/ }));
    expect(container.querySelector(".otl-now-num")?.textContent).toBe("55%");
    expect(container.querySelector(".otl-now")?.textContent).toContain("Team 3:");
    fireEvent.click(screen.getByRole("button", { name: /^Team 3/ }));
    expect(screen.getByText("Pick your team below to see its chance.")).toBeTruthy();
  });

  it("opens the table on the newest week", async () => {
    const width = vi.spyOn(HTMLElement.prototype, "scrollWidth", "get").mockReturnValue(900);
    // jsdom does no layout, so scrollLeft would not keep what is set: record it.
    const set = vi.fn<(v: number) => void>();
    const was = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "scrollLeft");
    Object.defineProperty(HTMLElement.prototype, "scrollLeft", {
      configurable: true,
      get: () => 0,
      set,
    });
    try {
      const { container } = view(ok);
      await screen.findByText("Playoff chances, week by week");
      expect(container.querySelectorAll(".otl-scroll")).toHaveLength(1);
      await waitFor(() => expect(set).toHaveBeenCalledWith(900));
      // the table's box has no width while <details> is closed: it moves again on opening
      set.mockClear();
      container.querySelector("details")?.dispatchEvent(new Event("toggle"));
      expect(set).toHaveBeenCalledWith(900);
    } finally {
      width.mockRestore();
      if (was) Object.defineProperty(HTMLElement.prototype, "scrollLeft", was);
    }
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
    expect(screen.getByLabelText("Your Sleeper username")).toBeTruthy(); // the chooser, in place
    cleanup();
    saveChoice(store, { leagueId: LEAGUE, username: "alice", name: "Alice's league" });
    app(store, () => Promise.resolve(answer(200, ODDS)));
    await openTab("Playoff odds");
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
    await openTab("Playoff odds");
    await screen.findByText("Playoff chances, week by week");
    expect(seen).toContain("https://x.test/api/v1/espn/leagues/555111/playoff-odds");
  });

  it("says when no ESPN league was sent yet", async () => {
    const store = new Store();
    savePlatform(store, "espn");
    app(store, () => Promise.resolve(answer(200, [])));
    // Nothing for any tab to read: the start page says how a league gets here.
    await screen.findByRole("heading", { level: 1, name: "Find your team" });
    const get = await screen.findByRole("link", { name: "Get the extension" });
    expect(get.getAttribute("href")).toBe("/app/extension/");
  });

  it("says the visit is old when a league was known before", async () => {
    const store = new Store();
    savePlatform(store, "espn");
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    markSeen(store, TOKEN);
    app(store, () => Promise.resolve(answer(200, [])));
    await openTab("Playoff odds");
    await screen.findByRole("heading", { name: "It's been over a week" });
  });
});

function bt(team: number, extra: Partial<BracketTeamOut> = {}): BracketTeamOut {
  return {
    team,
    title: 0,
    state: "in",
    outRound: null,
    opponent: null,
    winThis: null,
    projected: null,
    holes: [],
    titleIfFilled: null,
    ...extra,
  };
}

const BRACKET: BracketOut = {
  round: "semifinals",
  week: 15,
  basis: "points",
  readAt: "2026-12-23T00:00:00Z",
  twoWeek: false,
  note: null,
  caveats: [],
  reseed: false,
  rounds: [],
  teams: [
    bt(2, { title: 0.31, opponent: 3, winThis: 0.57, projected: 128 }),
    bt(3, { title: 0.22, opponent: 2, winThis: 0.43, projected: 121 }),
    bt(1, { title: 0.47, opponent: null, winThis: 1, projected: 120 }),
    bt(4, { state: "out", outRound: "quarterfinals" }),
  ],
};
const PLAYOFFS: Odds = { ...ODDS, inSeason: false, bracket: BRACKET };

describe("your chance once the playoffs have started", () => {
  it("is the title chance from the round, with the projected score", () => {
    const own = ownChance(PLAYOFFS, "playoffs", null);
    expect(own?.big).toBe("31%");
    expect(own?.about).toBe("to win the title, from the semifinals");
    expect(own?.detail).toBe(
      "From points so far. You're projected 128 to 121 this week, a 57% chance.",
    );
    expect(own?.spoken).toContain("Your chance to win the title, from the semifinals: 31%.");
  });

  it.each([
    [0.87, "an 87%"],
    [0.08, "an 8%"],
    [0.11, "an 11%"],
    [0.18, "an 18%"],
    [0.8, "an 80%"],
    [0.12, "a 12%"],
    [0.57, "a 57%"],
    [0.008, "a <1%"],
  ])("says %f as %s", (winThis, words) => {
    const teams = [bt(2, { title: 0.31, opponent: 3, winThis, projected: 128 })];
    const other = bt(3, { opponent: 2, projected: 121 });
    const odds = { ...PLAYOFFS, bracket: { ...BRACKET, teams: [...teams, other] } };
    expect(ownChance(odds, "title", null)?.detail).toContain(`, ${words} chance.`);
  });

  it("does not change with the chart's switch, and says the lineup basis plainly", () => {
    const lineup = { ...PLAYOFFS, bracket: { ...BRACKET, basis: "lineup" as const } };
    expect(ownChance(lineup, "title", null)?.detail).toBe(
      "You're projected 128 to 121 this week, a 57% chance.",
    );
    expect(ownChance(lineup, "title", null)?.big).toBe("31%");
  });

  it("says what is missing from a lineup, the opponent's too, and what filling it all is worth", () => {
    const gap = (team: number, holes: string[], titleIfFilled: number | null) =>
      bt(team, {
        title: 0.31,
        opponent: team === 2 ? 3 : 2,
        winThis: 0.57,
        projected: team === 2 ? 128 : 121,
        holes,
        titleIfFilled,
      });
    const rest = BRACKET.teams.filter((t) => t.team !== 2 && t.team !== 3);
    const bracket = (mineHoles: string[], theirHoles: string[]) => ({
      ...PLAYOFFS,
      bracket: {
        ...BRACKET,
        basis: "lineup" as const,
        teams: [gap(2, mineHoles, 0.29), gap(3, theirHoles, 0.2), ...rest],
      },
    });
    expect(ownChance(bracket(["no K set", "Smith (Out)"], []), "title", null)?.detail).toBe(
      "You're projected 128 to 121 this week, a 57% chance. Your lineup has gaps: no K set; Smith (Out). If every gap is filled: 29%.",
    );
    expect(ownChance(bracket([], ["no K set"]), "title", null)?.detail).toBe(
      "You're projected 128 to 121 this week, a 57% chance. Team 3's lineup has gaps: no K set. If every gap is filled: 29%.",
    );
    expect(ownChance(bracket([], []), "title", null)?.detail).toBe(
      "You're projected 128 to 121 this week, a 57% chance.",
    );
  });

  it("says a two-week round, a bye, and a picked team", () => {
    const two = { ...PLAYOFFS, bracket: { ...BRACKET, twoWeek: true } };
    expect(ownChance(two, "title", null)?.detail).toContain("over the two weeks");
    const bye = { ...PLAYOFFS, mine: 1 };
    expect(ownChance(bye, "title", null)?.detail).toBe(
      "From points so far. You're on a bye this week.",
    );
    const picked = { ...PLAYOFFS, mine: null, teamNames: { "3": "Lambs" } };
    const own = ownChance(picked, "title", 3);
    expect(own?.about).toBe("Lambs: to win the title, from the semifinals");
    expect(own?.detail).toContain("Lambs is projected 121 to 128");
    expect(ownChance(picked, "title", null)).toBeNull();
  });

  it("says out, missed and champion", () => {
    const out = ownChance({ ...PLAYOFFS, mine: 4 }, "title", null);
    expect(out?.big).toBe("Out");
    expect(out?.about).toBe("Out in the quarterfinals");
    const missed = {
      ...PLAYOFFS,
      bracket: { ...BRACKET, teams: [bt(2, { state: "out", outRound: null }), ...BRACKET.teams] },
    };
    expect(ownChance(missed, "title", null)?.about).toBe("Missed the playoffs");
    const done: Odds = {
      ...PLAYOFFS,
      bracket: {
        ...BRACKET,
        round: "done",
        teams: [bt(2, { state: "champion", title: 1 }), bt(3, { state: "out", outRound: "final" })],
      },
    };
    expect(ownChance(done, "title", null)?.big).toBe("Champion");
    expect(ownChance(done, "title", null)?.about).toBe("You won the title");
    expect(ownChance({ ...done, mine: 3 }, "title", null)?.about).toBe("Out in the final");
    expect(ownChance({ ...done, mine: null }, "title", 2)?.about).toBe(
      "Team 2: Team 2 won the title",
    );
  });

  it("says under 1% and over 99%, not 0 and 100", () => {
    const sure = {
      ...PLAYOFFS,
      bracket: {
        ...BRACKET,
        teams: [
          bt(2, { title: 0.999, opponent: 3, winThis: 0.999, projected: 130 }),
          bt(3, { title: 0.001, opponent: 2, winThis: 0.001, projected: 90 }),
        ],
      },
    };
    expect(ownChance(sure, "title", null)?.big).toBe("over 99%");
    expect(ownChance({ ...sure, mine: 3 }, "title", null)?.big).toBe("under 1%");
    expect(ownChance(sure, "title", null)?.detail).toContain(">99% chance");
  });

  it("is the old number when the answer has no bracket (an older server)", () => {
    const { bracket: _gone, ...older } = ODDS;
    expect(ownChance(older as Odds, "playoffs", null)?.big).toBe("15%");
  });

  it("shows on the page: the list, who is out, the note and what to trust", async () => {
    const answerOf = (odds: Odds) => () => Promise.resolve(answer(200, odds));
    const withCaveats = {
      ...PLAYOFFS,
      bracket: {
        ...BRACKET,
        note: "The league's own bracket could not be read: it is rebuilt from the seeds.",
        caveats: ["rebuilt from the seeds", "ESPN brackets are untested"],
      },
    };
    const { container } = render(
      <PlayoffOdds
        serverUrl="https://x.test"
        fetch={answerOf(withCaveats)}
        token={TOKEN}
        platform="sleeper"
        storage={new Store()}
        leagueId={LEAGUE}
        username="a"
      />,
    );
    await screen.findByRole("heading", { name: "Your title chance" });
    await screen.findByRole("heading", { name: "Before the playoffs started, week by week" });
    expect(container.querySelector(".otl-now-num")?.textContent).toBe("31%");
    const rows = [...container.querySelectorAll(".otl-bk-row")].map((r) => r.textContent);
    expect(rows).toHaveLength(3);
    expect(rows[0]).toContain("Team 2 (you)");
    expect(rows[0]).toContain("vs Team 3");
    expect(rows[1]).toMatch(/Team 3.*vs Team 2 \(you\).*22%/);
    expect(rows[2]).toMatch(/Team 1.*bye.*47%/);
    expect(container.querySelector(".otl-bk-out")?.textContent).toContain(
      "Team 4: out in the quarterfinals",
    );
    expect(screen.getByText("Good to a few points. Lineups can still change.")).toBeTruthy();
    expect(screen.getByText(/could not be read/)).toBeTruthy();
    expect(screen.getByText(/rebuilt from the seeds and the weeks played/)).toBeTruthy();
    expect(screen.getByText(/ESPN playoff brackets have not been tested/)).toBeTruthy();
  });

  it("shows a finished league without the 'lineups can still change' line", async () => {
    const done: Odds = {
      ...PLAYOFFS,
      bracket: {
        ...BRACKET,
        round: "done",
        teams: [bt(2, { state: "champion", title: 1 }), bt(3, { state: "out", outRound: "final" })],
      },
    };
    render(
      <PlayoffOdds
        serverUrl="https://x.test"
        fetch={() => Promise.resolve(answer(200, done))}
        token={TOKEN}
        platform="sleeper"
        storage={new Store()}
        leagueId={LEAGUE}
        username="a"
      />,
    );
    await screen.findByText("You won the title");
    expect(screen.queryByText(/Lineups can still change/)).toBeNull();
    expect(screen.getByText("Team 3: out in the final")).toBeTruthy();
  });
});

describe("the games left (issue #1928)", () => {
  const game = (week: number, team: number, opponent: number, chance: number) => [
    { week, team, opponent, chance },
    { week, team: opponent, opponent: team, chance: Math.round((1 - chance) * 100) / 100 },
  ];
  // Weeks 1 to 3 are played of 6: week 4 is this week, week 6's schedule is unknown.
  const LEFT: Odds = {
    ...ODDS,
    regularWeeks: 6,
    teamNames: { "1": "Little Lambs", "3": "Gurus" },
    ahead: [
      ...game(4, 2, 1, 0.3),
      ...game(4, 3, 4, 0.5),
      ...game(5, 2, 3, 0.62),
      ...game(5, 1, 4, 0.8),
    ],
  };
  const view = (odds: unknown, storage: TextStore = new Store()) =>
    render(
      <PlayoffOdds
        serverUrl="https://x.test"
        fetch={() => Promise.resolve(answer(200, odds))}
        token={TOKEN}
        platform="sleeper"
        storage={storage}
        leagueId={LEAGUE}
        username="a"
      />,
    );
  const card = () => screen.getByRole("heading", { name: /^Games left/ }).closest("section")!;
  const rows = () => [...card().querySelectorAll("li")].map((li) => li.textContent ?? "");

  it("lists your weeks with the opponent and the chance, under a line of expected wins", async () => {
    view(LEFT);
    await screen.findByRole("heading", { name: "Games left" });
    expect(card().querySelector("p")?.textContent).toBe("2 games left, about 0.9 wins expected.");
    expect(rows()).toHaveLength(2);
    expect(rows()[0]).toContain("Little Lambs");
    expect(rows()[1]).toContain("Gurus");
    expect(rows()[1]).toContain("62%");
    expect(card().querySelector<HTMLElement>(".otl-meter > span")?.style.width).toBe("62.0%");
    expect(card().textContent).toContain("Not counted: week 6, because the schedule");
  });

  it("gives this week's game no figure, and a link to This week", async () => {
    view(LEFT);
    await screen.findByRole("heading", { name: "Games left" });
    const first = card().querySelector("li")!;
    expect(first.textContent).not.toContain("%");
    expect(first.querySelector(".otl-meter")).toBeNull();
    expect(first.querySelector("a")?.getAttribute("href")).toBe("#week");
    expect(card().querySelectorAll("a")).toHaveLength(1);
  });

  it("follows the team picker, and says whose games they are", async () => {
    view(LEFT);
    await screen.findByRole("heading", { name: "Games left" });
    fireEvent.click(screen.getByRole("button", { name: /^Gurus/ }));
    expect(card().querySelector("h2")?.textContent).toBe("Games left for Gurus");
    expect(rows()[1]).toContain("Team 2 (you)");
    expect(rows()[1]).toContain("38%");
    // another team's chance is not painted as yours
    expect(card().querySelector(".otl-meter")?.hasAttribute("data-mine")).toBe(false);
  });

  it("asks you to pick a team first where none is yours, then shows its games", async () => {
    view({ ...LEFT, mine: null });
    await screen.findByText("Playoff chances, week by week");
    expect(screen.queryByRole("heading", { name: /^Games left/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /^Little Lambs/ }));
    expect(card().querySelector("h2")?.textContent).toBe("Games left for Little Lambs");
  });

  it("shows a week the team sits out, and says games against teams with a median game", async () => {
    view({ ...LEFT, medianGame: true, ahead: [...game(4, 2, 1, 0.3), ...game(5, 1, 3, 0.5)] });
    await screen.findByRole("heading", { name: "Games left" });
    expect(card().querySelector("p")?.textContent).toBe(
      "1 game against teams left, about 0.3 wins expected.",
    );
    expect(rows()[1]).toContain("No game this week");
  });

  it.each([
    ["the season is over", { ...LEFT, ahead: [] }],
    ["an older kept answer has no list", { ...LEFT, ahead: undefined, medianGame: undefined }],
  ])("draws no card when %s", async (_why, odds) => {
    view(odds);
    await screen.findByText("Playoff chances, week by week");
    expect(screen.queryByRole("heading", { name: /^Games left/ })).toBeNull();
  });
});
