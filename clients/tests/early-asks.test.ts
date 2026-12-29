/** What a page's own file says it asks for first (`early`), asked for by the early script
 * (site/early-start.ts) and handed over by core/early.ts. */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { pageAsks, withAsks } from "../scripts/early-start-plugin.mjs";
import { leagueAsks } from "../scripts/pages.mjs";
import { askGuess, ASKED_KEY, fetchEarly, forgetEarly } from "../src/core/early";
import { forLeague, startEarly } from "../src/site/early-start";

const HERE = "https://app.example";
const KEY = "key-0123456789abcdef";
const LEAGUE = "1180208371531350016";
const AGES = "/api/v1/ages?scoring=ppr";
const sent = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>();
const asked = (): string[] => sent.mock.calls.map(([url]) => url.replace(HERE, ""));
const withKey: RequestInit = { headers: { Authorization: `Bearer ${KEY}` } };
const sleeper = {
  "ontheclock.dashboard.v1": JSON.stringify({ token: KEY }),
  "ontheclock.league.v1": JSON.stringify({ leagueId: LEAGUE, username: "me_2" }),
};
const espn = { "ontheclock.league.platform.v1": "espn", "ontheclock.league.espn.v1": "123" };

function keep(saved: Record<string, string>): Storage {
  localStorage.clear();
  for (const [key, value] of Object.entries(saved)) localStorage.setItem(key, value);
  return localStorage;
}

beforeEach(() => {
  forgetEarly();
  keep({});
  sent.mockReset();
  sent.mockImplementation((url) => Promise.resolve(new Response(url)));
  vi.stubGlobal("fetch", sent);
});
afterEach(() => {
  vi.unstubAllGlobals();
  document.head.replaceChildren();
});

describe("a page's own first question", () => {
  it("is asked as its file says, and handed to the page", async () => {
    askGuess(HERE, KEY, AGES, localStorage);
    await fetchEarly(`${HERE}${AGES}`, withKey);
    expect(asked()).toEqual([AGES]);
    expect(localStorage.getItem(ASKED_KEY)).toBeNull();
  });

  it("is asked the way the page ended up asking last time", async () => {
    const half = "/api/v1/ages?scoring=half";
    askGuess(HERE, KEY, AGES, localStorage);
    await fetchEarly(`${HERE}${half}`, withKey);
    expect(asked()).toEqual([AGES, half]);
    // The one nobody wants is given up.
    expect(sent.mock.calls[0]?.[1]?.signal?.aborted).toBe(true);

    forgetEarly();
    sent.mockClear();
    askGuess(HERE, KEY, AGES, localStorage);
    await fetchEarly(`${HERE}${half}`, withKey);
    expect(asked()).toEqual([half]);
  });

  it("learns from the page's first question only, not from a choice made on it", async () => {
    askGuess(HERE, KEY, AGES, localStorage);
    await fetchEarly(`${HERE}${AGES}`, withKey);
    await fetchEarly(`${HERE}/api/v1/ages?scoring=standard`, withKey);
    expect(localStorage.getItem(ASKED_KEY)).toBeNull();
  });

  it("is the file's own when what was kept is broken or no plain query", () => {
    for (const kept of ["{", "7", JSON.stringify({ "/api/v1/ages": "x=<script>" })]) {
      forgetEarly();
      sent.mockClear();
      askGuess(HERE, KEY, AGES, keep({ [ASKED_KEY]: kept }));
      expect(asked()).toEqual([AGES]);
    }
  });
});

describe("a question about the visit's league", () => {
  it("names the league chosen, and whose it is, on Sleeper", () => {
    const store = keep(sleeper);
    const league = `/api/v1/sleeper/leagues/${LEAGUE}`;
    expect(forLeague("{league}/awards{user}", store)).toBe(`${league}/awards?user=me_2`);
    expect(forLeague("{league}/players?{mine}page=1", store)).toBe(
      `${league}/players?user=me_2&page=1`,
    );
    expect(forLeague("{league}/prizes", store)).toBe(`${league}/prizes`);
    expect(
      forLeague("{league}/awards{user}", store, "#awards/sleeper/1180208371531350017/other"),
    ).toBe("/api/v1/sleeper/leagues/1180208371531350017/awards?user=other");
  });

  it("names no person on ESPN, and is not asked without a league", () => {
    expect(forLeague("{league}/awards{user}", keep(espn))).toBe("/api/v1/espn/leagues/123/awards");
    expect(forLeague("{league}/players?{mine}page=1", keep(espn))).toBe(
      "/api/v1/espn/leagues/123/players?page=1",
    );
    expect(forLeague("{league}/awards{user}", keep({}))).toBeNull();
    const odd = { ...espn, "ontheclock.league.espn.v1": "../me" };
    expect(forLeague("{league}/awards{user}", keep(odd))).toBeNull();
    expect(forLeague(AGES, keep({}))).toBe(AGES);
  });
});

describe("the early script", () => {
  const open = (saved: Record<string, string>, pathname: string, asks: unknown, hash = "") => {
    const tag = document.createElement("script");
    tag.dataset.asks = JSON.stringify(asks);
    document.head.append(tag);
    startEarly({
      document,
      localStorage: keep(saved),
      location: { origin: HERE, pathname, hash, search: "" },
      history: { state: null },
    } as unknown as Window & typeof globalThis);
    return asked();
  };

  it("asks for what the page's file names, a league's only with a league", () => {
    const asks = [AGES, "{league}/trade-league{user}"];
    expect(open(sleeper, "/app/ages/", asks)).toEqual([
      "/auth/me",
      AGES,
      `/api/v1/sleeper/leagues/${LEAGUE}/trade-league?user=me_2`,
    ]);
  });

  it("asks for nothing of it for someone signed out", () => {
    expect(open({}, "/app/ages/", [AGES])).toEqual(["/auth/me"]);
  });

  it("asks on the League page for the page under More that opens, no other", () => {
    const asks = { awards: ["{league}/awards{user}"], luck: ["{league}/luck{user}"] };
    const got = open(sleeper, "/app/league/", asks, "#luck");
    expect(got.filter((path) => /awards|luck/.test(path))).toEqual([
      `/api/v1/sleeper/leagues/${LEAGUE}/luck?user=me_2`,
    ]);
  });
});

describe("the code of what the League page opens on", () => {
  const files = (saved: Record<string, string>, hash = ""): string[] => {
    document.head.replaceChildren();
    const tag = document.createElement("script");
    tag.dataset.parts = JSON.stringify({ ThisWeek: [0], StartPage: [1], Lineup: [2, 0] });
    tag.dataset.names = "week start lineup";
    tag.dataset.from = "../assets/";
    document.head.append(tag);
    startEarly({
      document,
      localStorage: keep(saved),
      location: { origin: HERE, pathname: "/app/league/", hash, search: "" },
      history: { state: null },
    } as unknown as Window & typeof globalThis);
    const links = document.querySelectorAll<HTMLLinkElement>("link[rel=modulepreload]");
    return [...links].map((link) => link.getAttribute("href") ?? "");
  };
  const signedIn = { "ontheclock.dashboard.v1": sleeper["ontheclock.dashboard.v1"] };

  it("is the open tab's, every file of it", () => {
    expect(files(sleeper)).toEqual(["../assets/week.js"]);
    expect(files({ ...signedIn, ...espn })).toEqual(["../assets/week.js"]);
    expect(files(sleeper, "#lineup")).toEqual(["../assets/lineup.js", "../assets/week.js"]);
  });

  it("is the start page's with no league chosen, and nothing signed out", () => {
    expect(files(signedIn)).toEqual(["../assets/start.js"]);
    expect(files({ ...signedIn, "ontheclock.league.platform.v1": "yahoo" })).toEqual([
      "../assets/week.js",
    ]);
    expect(files({})).toEqual([]);
  });
});

describe("the build", () => {
  const PAGE = '<script type="module" async crossorigin src="../assets/early-1.js"></script>';

  it("names a page's first questions on the early script, and nothing on a page with none", () => {
    expect(withAsks(PAGE, "/ages/index.html", [AGES])).toContain(` data-asks='["${AGES}"]' `);
    expect(withAsks(PAGE, "/ages/index.html", [])).toBe(PAGE);
  });

  it("takes them from the page's own file, for League from every page under More", () => {
    const pages = [{ file: "ages/index.html", early: [AGES] }, { file: "b/index.html" }];
    expect(pageAsks("/ages/index.html", pages)).toEqual([AGES]);
    expect(pageAsks("/b/index.html", pages)).toEqual([]);
    expect(pageAsks("/league/index.html")).toEqual(leagueAsks());
    expect(leagueAsks().awards).toEqual(["{league}/awards{user}"]);
  });
});
