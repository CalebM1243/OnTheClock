/** Yahoo leagues on the page of all leagues (issue #1466), beside Sleeper's and ESPN's: one
 * list, one count, and what the page says when Yahoo can't be read. Made-up leagues. While
 * Yahoo is switched off for the person, nothing is asked about it. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { LineupOut, WaiverAdvice } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import { loadMyLeagues, renewedIn, weekFrom, type MyLeague } from "../src/league/all-leagues";
import { COUNT_KEY } from "../src/league/league-count";
import { forgetWeeks } from "../src/league/AllLeagues";
import { LeagueApp } from "../src/league/LeagueApp";
import { loadPlatform, loadYahooChoice, saveChoice, saveYahooChoice } from "../src/league/load";
import { yahooAsk } from "../src/league/yahoo-ask";
import { rememberPlatform } from "../src/site/league-link";
import { forgetAccountProbe, probeAccount } from "../src/site/account-probe";
import { YAHOO_AGAIN, YAHOO_FIRST } from "../src/site/problem-words";

const id = (n: number): string => `11802083715313500${n + 10}`;
const espnId = (n: number): string => `${1754690 + n}`;
const NOW = Date.parse("2026-12-24T19:20:00Z");
const TOKEN = "league-token-0123456789";
const SUNDAY = "2026-12-27T18:00:00Z";
const FRIDAY = "2026-12-25T21:30:00Z";

const player = (name: string, kickoff: string) => ({
  playerId: name,
  name,
  position: "RB",
  team: "KC",
  injury: null,
  projected: 10,
  low: 3,
  high: 18,
  locked: false,
  rain: false,
  counted: null,
  kickoff,
});

/** A lineup with one change to make before `kickoff`, or none. */
function lineup(team: string, kickoff: string | null, more: Partial<LineupOut> = {}): LineupOut {
  const change = (at: string) => ({
    start: player(`${team} Starter`, at),
    sit: player(`${team} Sitter`, at),
    pointsChange: 3.4,
    oddsChange: 0.02,
    moves: [],
  });
  return {
    week: 16,
    team,
    opponent: "Rams",
    noOdds: null,
    notes: [],
    startersKnown: true,
    fine: kickoff === null,
    oddsSet: 0.65,
    oddsBest: 0.68,
    oddsIfTheyFix: null,
    pointsSet: 96.4,
    pointsBest: 110.2,
    weeklySource: "sleeper",
    opponentPoints: 118.6,
    holes: [],
    changes: kickoff === null ? [] : [change(kickoff)],
    upside: null,
    closeCalls: [],
    best: [{ slot: "RB", player: player("Anyone", SUNDAY) }],
    projectionsAt: "2026-12-24T12:00:00Z",
    rainPending: false,
    ...more,
  };
}

const waivers = (more: Partial<WaiverAdvice> = {}): WaiverAdvice => ({
  season: 2026,
  played: [],
  lookAgain: null,
  guillotine: null,
  week: 16,
  budgetLeft: null,
  projectionsAt: "2026-12-24T12:00:00Z",
  starters: [],
  roster: [],
  moves: [],
  streams: [],
  linesAt: null,
  injuriesAt: null,
  hasDefenders: false,
  weeklySource: "sleeper",
  smallMoves: false,
  wednesdayForecast: false,
  lockHold: "",
  trendingAt: null,
  newsWindow: null,
  refreshSeconds: null,
  alerts: [],
  irReturns: [],
  resting: [],
  trending: [],
  keepsPlayers: true,
  ...more,
});

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem = (key: string): string | null => this.data.get(key) ?? null;
  setItem = (key: string, value: string): void => void this.data.set(key, value);
}

type Reply = readonly [status: number, body?: unknown];
interface League {
  readonly site: "sleeper" | "espn" | "yahoo";
  readonly name: string;
  readonly listed?: Record<string, unknown>;
  readonly lineup?: () => Reply;
  readonly waivers?: () => Reply;
}

/** A server with these leagues, and every address it was asked for. */
function server(leagues: Readonly<Record<string, League>>, yahooList?: Reply) {
  const urls: string[] = [];
  const of = (site: string) => Object.entries(leagues).filter(([, l]) => l.site === site);
  const reply = (url: string): Reply => {
    if (/\/users\/[^/]+\/leagues/.test(url)) {
      const row = ([leagueId, l]: [string, League]) => ({
        leagueId,
        name: l.name,
        teams: 12,
        guillotine: false,
        draftId: null,
        draftStart: null,
        status: "in_season",
        ...l.listed,
      });
      return [200, of("sleeper").map(row)];
    }
    if (url.endsWith("/practice/espn-leagues")) {
      return [200, of("espn").map(([leagueId, l]) => ({ leagueId, name: l.name, ...l.listed }))];
    }
    if (url.endsWith("/api/v1/espn/leagues")) {
      const row = ([leagueId, l]: [string, League]) => ({
        leagueId,
        season: 2026,
        readAt: "2026-12-24T19:00:00Z",
        drafted: true,
        seasonOver: false,
        ...l.listed,
      });
      return [200, of("espn").map(row)];
    }
    if (url.endsWith("/api/v1/yahoo/leagues")) {
      const row = ([leagueId, l]: [string, League]) => ({
        leagueId,
        name: l.name,
        teams: 12,
        season: "2026",
        status: "in_season",
        ...l.listed,
      });
      const none: Reply = [424, { detail: YAHOO_FIRST }];
      return yahooList ?? (of("yahoo").length > 0 ? [200, of("yahoo").map(row)] : none);
    }
    const one = /\/leagues\/([^/]+)\/(lineup|waivers)/.exec(url);
    const league = one === null ? undefined : leagues[one[1] as string];
    if (league === undefined) return url.includes("practice") ? [200, []] : [404];
    return one?.[2] === "lineup"
      ? (league.lineup?.() ?? [200, lineup(league.name, null)])
      : (league.waivers?.() ?? [200, waivers()]);
  };
  return {
    urls,
    weeks: () => urls.filter((url) => /\/(lineup|waivers)/.test(url)).length,
    fetch: (url: string) => {
      urls.push(url);
      const [status, body] = reply(url);
      return Promise.resolve({ status, json: () => Promise.resolve(body ?? {}) });
    },
  };
}

/** The League page as a visit by someone known to be in several leagues. */
function visit(at: ReturnType<typeof server>, several = true, now = () => NOW): Store {
  const store = new Store();
  store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
  saveChoice(store, { leagueId: id(80), username: "me", name: "Chosen" });
  if (several) store.setItem(COUNT_KEY, JSON.stringify({ n: 3, at: NOW }));
  render(<LeagueApp serverUrl="https://x.test" storage={store} fetch={at.fetch} now={now} />);
  return store;
}

/** The listed leagues' cards (not the one for the league used last, shown when unlisted). */
const cards = (): HTMLElement[] => [
  ...document.querySelectorAll<HTMLElement>(".ola-card:not(.ola-last)"),
];
const names = (): string[] => cards().map((c) => c.querySelector("h2")?.textContent ?? "");
const said = (name: string): string => {
  const card = cards().find((c) => c.querySelector("h2")?.textContent === name);
  return (card?.textContent ?? "").replace(/\s+/g, " ").trim();
};
const sum = (): string => document.querySelector(".ola-sum")?.textContent ?? "";

beforeEach(forgetWeeks);
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  forgetAccountProbe();
});

/** The server's `GET /auth/me`, with the Yahoo switch on or off for this account. */
async function switched(on: boolean): Promise<void> {
  forgetAccountProbe();
  const body = { google: true, signedIn: true, features: on ? ["yahoo_leagues"] : [] };
  vi.stubGlobal("fetch", () =>
    Promise.resolve(new Response(JSON.stringify(body), { status: 200 })),
  );
  await probeAccount();
}

const change = (name: string, kickoff: string): League => ({
  site: "sleeper",
  name,
  lineup: () => [200, lineup(name, kickoff)],
});

const yahooId = (n: number): string => `47100000${6000 + n}`;
const yahoo = (name: string, more: Partial<League> = {}): League => ({
  site: "yahoo",
  name,
  ...more,
});
const CREDIT = "Fantasy data provided by Yahoo Fantasy";
const fromYahoo = (): HTMLElement | null => screen.queryByText(CREDIT);
const ofYahoo = (at: ReturnType<typeof server>): string[] =>
  at.urls
    .filter((url) => url.includes("/yahoo/"))
    .map((url) => url.replace("https://x.test/api/v1/yahoo/", ""));

const four = () => ({
  [id(1)]: change("Sleeper one", SUNDAY),
  [espnId(2)]: { ...change("Espn one", SUNDAY), site: "espn" as const },
  [yahooId(3)]: { ...change("Yahoo Friday", FRIDAY), site: "yahoo" as const },
  [yahooId(4)]: yahoo("Yahoo calm"),
});
const two = () => ({ [id(1)]: change("One", SUNDAY), [id(2)]: change("Two", FRIDAY) });

describe("while Yahoo is switched off", () => {
  it.each([
    ["the server says it is off", () => switched(false)],
    ["the server was never asked", () => Promise.resolve().then(forgetAccountProbe)],
    [
      "the account check fails",
      async () => {
        forgetAccountProbe();
        vi.stubGlobal("fetch", () => Promise.reject(new Error("offline")));
        await probeAccount();
      },
    ],
  ])("asks nothing about Yahoo and lists the rest when %s", async (_why, arrange) => {
    await arrange();
    const at = server(four());
    const store = visit(at);
    await waitFor(() => expect(sum()).toBe("Both leagues need something"));
    expect(names().sort()).toEqual(["Espn one", "Sleeper one"]);
    expect(ofYahoo(at)).toEqual([]);
    expect(document.body.querySelector(".ola")?.textContent).not.toContain("Yahoo");
    expect(fromYahoo()).toBeNull();
    expect(JSON.parse(store.getItem(COUNT_KEY) ?? "{}")).toMatchObject({ n: 2 });
  });

  it("asks nothing about Yahoo when the leagues are only counted", async () => {
    await switched(false);
    const at = server(four());
    const mine = await loadMyLeagues(
      { fetch: at.fetch, serverUrl: "https://x.test", token: TOKEN },
      "me",
    );
    expect(mine.leagues.map((l) => l.platform).sort()).toEqual(["espn", "sleeper"]);
    expect(mine).not.toHaveProperty("yahooEnded");
    expect(ofYahoo(at)).toEqual([]);
    expect(yahooAsk(new Store())).toBe("off");
  });

  it("asks once the server says Yahoo is on, without a new visit", async () => {
    forgetAccountProbe();
    const at = server(four());
    visit(at);
    await waitFor(() => expect(sum()).toBe("Both leagues need something"));
    expect(ofYahoo(at)).toEqual([]);
    await switched(true);
    await waitFor(() => expect(cards()).toHaveLength(4));
    expect(ofYahoo(at)).toContain("leagues");
  });
});

describe("Yahoo leagues on the page of all leagues", () => {
  beforeEach(() => switched(true));

  it("lists them with the others, counts them and says where their data is from", async () => {
    const at = server(four());
    const store = visit(at);
    await waitFor(() => expect(sum()).toBe("3 of 4 leagues need something"));
    await waitFor(() => expect(names()[0]).toBe("Yahoo Friday"));
    expect(cards()).toHaveLength(4);
    expect(said("Yahoo Friday")).toContain("Yahoo");
    expect(said("Yahoo Friday")).toContain("Start Yahoo Friday Starter");
    expect(said("Yahoo calm")).toContain("All set");
    await waitFor(() => expect(fromYahoo()).not.toBeNull());
    expect(screen.getAllByText(CREDIT)).toHaveLength(1);
    expect(JSON.parse(store.getItem(COUNT_KEY) ?? "{}")).toMatchObject({
      n: 4,
      sites: { sleeper: 1, espn: 1, yahoo: 2 },
    });
  });

  it("asks for the list once and for each league's two answers once", async () => {
    const at = server(four());
    visit(at);
    await waitFor(() => expect(sum()).toBe("3 of 4 leagues need something"));
    const asked = ofYahoo(at).filter((url) => !url.endsWith("/last-week"));
    expect(asked.sort()).toEqual(
      [
        "leagues",
        `leagues/${yahooId(3)}/lineup`,
        `leagues/${yahooId(3)}/waivers`,
        `leagues/${yahooId(4)}/lineup`,
        `leagues/${yahooId(4)}/waivers`,
      ].sort(),
    );
    // How last week ended: at most once a league.
    const last = ofYahoo(at).filter((url) => url.endsWith("/last-week"));
    expect(new Set(last).size).toBe(last.length);
  });

  it("opens a Yahoo league on a tap", async () => {
    const store = visit(server(four()));
    await waitFor(() => expect(sum()).toBe("3 of 4 leagues need something"));
    fireEvent.click(screen.getByRole("button", { name: "Yahoo calm" }));
    expect(loadPlatform(store)).toBe("yahoo");
    expect(loadYahooChoice(store)).toMatchObject({ leagueId: yahooId(4), name: "Yahoo calm" });
  });

  it("says a failed read on that league's own row", async () => {
    const lost = () => [503, {}] as const;
    visit(
      server({
        ...four(),
        [yahooId(4)]: yahoo("Yahoo calm", { lineup: lost, waivers: lost }),
      }),
    );
    await waitFor(() => expect(said("Yahoo calm")).toContain("We couldn't load this league."));
    await waitFor(() => expect(said("Yahoo Friday")).toContain("65% to win"));
    expect(said("Sleeper one")).toContain("65% to win");
  });

  it("points to connecting again when Yahoo ended the permission during a read", async () => {
    const ended = () => [424, { detail: YAHOO_AGAIN }] as const;
    visit(server({ ...four(), [yahooId(4)]: yahoo("Gone", { lineup: ended, waivers: ended }) }));
    await waitFor(() => expect(said("Gone")).toContain(YAHOO_AGAIN));
    expect(said("Gone")).toContain("Connect Yahoo");
    expect(sum()).toContain("1 not read this week");
  });

  it("says when a Yahoo league that hasn't drafted drafts, read from its settings", async () => {
    const at = server({
      ...two(),
      [yahooId(5)]: yahoo("To come", { listed: { status: "pre_draft" } }),
    });
    const draft = Date.parse("2027-08-28T23:00:00Z");
    const plain = at.fetch;
    const fetch = (url: string) =>
      url.endsWith(`/yahoo/leagues/${yahooId(5)}/format`)
        ? (at.urls.push(url),
          Promise.resolve({ status: 200, json: () => Promise.resolve({ draftStart: draft }) }))
        : plain(url);
    const store = new Store();
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    saveChoice(store, { leagueId: id(80), username: "me", name: "Chosen" });
    store.setItem(COUNT_KEY, JSON.stringify({ n: 3, at: NOW }));
    render(<LeagueApp serverUrl="https://x.test" storage={store} fetch={fetch} now={() => NOW} />);
    await waitFor(() => expect(said("To come")).toContain("Aug 28"));
    expect(ofYahoo(at).filter((url) => url.endsWith("/format"))).toHaveLength(1);
    // A league that hasn't drafted has no week to read.
    expect(ofYahoo(at).filter((url) => /lineup|waivers/.test(url))).toEqual([]);
  });

  it.each([
    ["not connected", [424, { detail: YAHOO_FIRST }]],
    ["not switched on after all", [404, {}]],
    ["no account to connect with", [409, {}]],
    ["a lost answer, in a browser that never used Yahoo", [500, {}]],
  ] as const)("says nothing of Yahoo when it is %s", async (_why, answer) => {
    const store = visit(server(two(), answer));
    await waitFor(() => expect(sum()).toBe("Both leagues need something"));
    expect(document.body.querySelector(".ola")?.textContent).not.toContain("Yahoo");
    expect(fromYahoo()).toBeNull();
    expect(JSON.parse(store.getItem(COUNT_KEY) ?? "{}")).toMatchObject({ n: 2 });
  });

  it("says Yahoo's list didn't load when Yahoo doesn't answer", async () => {
    visit(server(two(), [502, { detail: "Unexpected data from Yahoo" }]));
    expect(await screen.findByText("Your Yahoo leagues didn't load.")).toBeTruthy();
    await waitFor(() => expect(sum()).toBe("Both leagues need something"));
  });

  it("offers to connect again when Yahoo ended the permission", async () => {
    visit(server(two(), [424, { detail: YAHOO_AGAIN }]));
    expect(await screen.findByText(YAHOO_AGAIN)).toBeTruthy();
    const link = screen.getByRole("link", { name: "Connect Yahoo" });
    expect(link.getAttribute("href")).toBe("/app/account/#yahoo");
    expect(fromYahoo()).toBeNull();
  });
});

describe("a browser that has had a Yahoo league", () => {
  /** The Yahoo league was the one used last; the server's switch is not known here. */
  function back(at: ReturnType<typeof server>): Store {
    forgetAccountProbe();
    const store = new Store();
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    saveChoice(store, { leagueId: id(80), username: "me" });
    saveYahooChoice(store, { leagueId: yahooId(1), name: "Old" });
    store.setItem(COUNT_KEY, JSON.stringify({ n: 3, at: NOW }));
    render(
      <LeagueApp serverUrl="https://x.test" storage={store} fetch={at.fetch} now={() => NOW} />,
    );
    return store;
  }

  it("asks for Yahoo's list without the server's word, and lists what it has", async () => {
    const at = server(four());
    back(at);
    await waitFor(() => expect(cards()).toHaveLength(4));
    expect(ofYahoo(at).filter((url) => url === "leagues")).toHaveLength(1);
  });

  it("says a lost answer", async () => {
    back(server(two(), [500, {}]));
    expect(await screen.findByText("Your Yahoo leagues didn't load.")).toBeTruthy();
  });

  it("names both sites when two lists are lost", async () => {
    const at = server(two(), [502, {}]);
    const fetch = (url: string) =>
      url.endsWith("/api/v1/espn/leagues")
        ? Promise.resolve({ status: 500, json: () => Promise.resolve({}) })
        : at.fetch(url);
    forgetAccountProbe();
    const store = new Store();
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    saveChoice(store, { leagueId: id(80), username: "me" });
    saveYahooChoice(store, { leagueId: yahooId(1), name: "Old" });
    store.setItem(COUNT_KEY, JSON.stringify({ n: 3, at: NOW }));
    render(<LeagueApp serverUrl="https://x.test" storage={store} fetch={fetch} now={() => NOW} />);
    expect(await screen.findByText("Your ESPN and Yahoo leagues didn't load.")).toBeTruthy();
  });

  it("shows the Yahoo league used last while the lists are read, and opens it", async () => {
    const at = server(two(), [500, {}]);
    const store = new Store();
    forgetAccountProbe();
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    saveChoice(store, { leagueId: id(80), username: "me" });
    saveYahooChoice(store, { leagueId: yahooId(1), name: "Old" });
    rememberPlatform(store, "yahoo");
    store.setItem(COUNT_KEY, JSON.stringify({ n: 3, at: NOW }));
    render(
      <LeagueApp serverUrl="https://x.test" storage={store} fetch={at.fetch} now={() => NOW} />,
    );
    const last = await screen.findByRole("button", { name: "Old" });
    expect(last.closest(".ola-last")?.textContent).toContain("Yahoo");
  });
});

describe("the same Yahoo league in two seasons", () => {
  const base = {
    teams: 12,
    username: null,
    undrafted: false,
    draftAt: null,
    over: false,
    readAt: null,
  };
  const league = (leagueId: string, name: string): MyLeague => ({
    ...base,
    platform: "yahoo",
    leagueId,
    name,
  });

  it("counts the same name in a later game as renewed, and nothing else", () => {
    const now = league("461000006007", "Office");
    const then = league("449000006007", "Office");
    expect(renewedIn(then, [now, then])).toBe(true);
    expect(renewedIn(now, [now, then])).toBe(false);
    expect(renewedIn(then, [league("461000006008", "Other"), then])).toBe(false);
    expect(renewedIn(then, [{ ...now, platform: "espn" }, then])).toBe(false);
  });

  it("goes by what Sleeper says for a Sleeper league", () => {
    const then: MyLeague = { ...base, platform: "sleeper", leagueId: id(1), name: "Office" };
    const now: MyLeague = { ...then, leagueId: id(2), renewedFrom: id(1) };
    expect(renewedIn(then, [now, then])).toBe(true);
    expect(renewedIn(then, [{ ...now, renewedFrom: null }, then])).toBe(false);
  });
});

describe("a week that can't be read because Yahoo isn't connected", () => {
  const problem = (message: string) => ({ kind: "problem" as const, message });

  it.each([YAHOO_AGAIN, YAHOO_FIRST])("is quiet, with the words: %s", (message) => {
    expect(weekFrom(problem(message), problem(message), "yahoo")).toEqual({
      kind: "quiet",
      message,
    });
  });

  it("stays a problem to try again for anything else", () => {
    expect(weekFrom(problem("Try again."), problem("Try again."), "yahoo").kind).toBe("problem");
  });
});
