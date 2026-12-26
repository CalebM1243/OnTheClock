import { addLeague } from "./more-tabs";
/** A Yahoo league on the League page, and connecting Yahoo on the account page (#1139). */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { AccountFetch } from "../src/account/load";
import { YahooCard, type YahooWindow } from "../src/account/YahooCard";
import { COUNT_KEY } from "../src/league/league-count";
import type { TextStore } from "../src/dashboard/remembered";
import { howSureText } from "../src/league/HowSure";
import { LeagueApp } from "../src/league/LeagueApp";
import {
  chosenLeague,
  loadChoice,
  loadLeagueAdvice,
  loadPlatform,
  loadTransactions,
  loadYahooChoice,
  loadYahooLeagues,
  loadYahooNotes,
  saveChoice,
  saveYahooChoice,
  YAHOO_404,
  YAHOO_CHOICE_KEY,
  YAHOO_DOWN,
  type LeagueFetch,
} from "../src/league/load";
import { countIsOld, hasSeveral, readCount } from "../src/league/league-count";
import { platformLink, siteName } from "../src/league/platform-link";
import { loadLineup } from "../src/league/lineup-load";
import { deviceLeague } from "../src/league/account-league";
import { DRAFTS_KEY } from "../src/league/draft-note";
import { KIND_KEY } from "../src/league/kind";
import { readDrafts } from "../src/league/OtherDraft";
import { loadPower } from "../src/league/power-load";
import { loadTradeLeague } from "../src/league/trade-load";
import { leftOutText } from "../src/league/YahooLeague";
import { forgetAccountProbe, probeAccount } from "../src/site/account-probe";
import { ConnectYahoo } from "../src/site/ConnectYahoo";
import {
  leagueOnLeaguePage,
  loadSetupWithLeague,
  nameYahoo,
  rememberPlatform,
  rememberSleeper,
  rememberYahoo,
  writeLeagueToSetup,
} from "../src/site/league-link";
import { loadSetup, saveSetup, SETUP_KEY } from "../src/site/league-setup";
import { LAST_READ_KEY, rememberRead } from "../src/site/last-read";
import { rememberFacts } from "../src/site/ready";
import { practiceHref } from "../src/site/practice-link";
import { Problem } from "../src/site/Problem";
import { YAHOO_AGAIN, YAHOO_FIRST } from "../src/site/problem-words";
import { clearSavedLeague } from "../src/site/saved-league";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  forgetAccountProbe();
});

const TOKEN = "league-token-0123456789";
const BASE = "https://x.test";
const YAHOO = "471000006288";
const LISTED = [
  { leagueId: YAHOO, name: "Made-up League", teams: 10, season: "2026", status: "in_season" },
  { leagueId: "471000000042", name: "Second <b>One</b>", teams: null, season: null, status: "x" },
];

class Store implements TextStore {
  readonly data = new Map<string, string>([
    ["ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN })],
  ]);
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

const answer = (status: number, body: unknown = {}) => ({
  status,
  json: () => Promise.resolve(body),
});

function server(routes: Record<string, ReturnType<typeof answer>>) {
  const urls: string[] = [];
  const fetch: LeagueFetch = (url) => {
    urls.push(url);
    const path = new URL(url).pathname;
    const found = Object.entries(routes).find(([end]) => path.endsWith(end));
    return Promise.resolve(found?.[1] ?? answer(404, { detail: "no" }));
  };
  return { urls, fetch };
}

/** The server's `GET /auth/me`, with the Yahoo switch on or off for this account. */
function switched(on: boolean): void {
  forgetAccountProbe();
  const body = { google: true, signedIn: true, features: on ? ["yahoo_leagues"] : [] };
  vi.stubGlobal("fetch", () =>
    Promise.resolve(new Response(JSON.stringify(body), { status: 200 })),
  );
}

function view(store: Store, fetch: LeagueFetch) {
  return render(<LeagueApp serverUrl={BASE} storage={store} fetch={fetch} now={() => 0} />);
}

describe("the off switch", () => {
  it("offers no Yahoo while it is off", async () => {
    switched(false);
    view(new Store(), server({}).fetch);
    await probeAccount();
    expect(await screen.findByRole("button", { name: /^ESPN/ })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Yahoo/ })).toBeNull();
  });

  it("offers Yahoo where the server says it is on", async () => {
    switched(true);
    view(new Store(), server({}).fetch);
    const yahoo = await screen.findByRole("button", { name: /^Yahoo/ });
    expect(yahoo.textContent).toContain("Connect your Yahoo account");
  });

  it("offers it to an account that uses an access key too", async () => {
    switched(false);
    const { fetch } = server({ "/yahoo/account": answer(200, { available: true }) });
    view(new Store(), fetch);
    expect(await screen.findByRole("button", { name: /^Yahoo/ })).toBeTruthy();
  });

  it("points a pasted Yahoo link at the Yahoo button only where there is one", async () => {
    for (const on of [true, false]) {
      switched(on);
      const { unmount } = view(new Store(), server({}).fetch);
      if (on) await screen.findByRole("button", { name: /^Yahoo/ });
      fireEvent.input(screen.getByLabelText("Sleeper league link or number"), {
        target: { value: "https://football.fantasysports.yahoo.com/f1/6288" },
      });
      fireEvent.click(screen.getByRole("button", { name: "Use this league" }));
      const words = screen.getByRole("alert").textContent ?? "";
      expect(words).toContain(on ? "Choose Yahoo above" : "not Yahoo");
      unmount();
    }
  });
});

describe("choosing a Yahoo league", () => {
  async function choose(routes: Record<string, ReturnType<typeof answer>>) {
    switched(true);
    const store = new Store();
    const { urls, fetch } = server(routes);
    view(store, fetch);
    fireEvent.click(await screen.findByRole("button", { name: /^Yahoo/ }));
    return { store, urls };
  }

  it("lists the account's leagues and reads the picked one", async () => {
    const { store, urls } = await choose({ "/yahoo/leagues": answer(200, LISTED) });
    const list = await screen.findByRole("list", { name: "Your Yahoo leagues" });
    expect(list.textContent).toContain("10 teams · 2026");
    expect(list.textContent).toContain("Second <b>One</b>"); // text, never HTML
    fireEvent.click(screen.getByRole("button", { name: /Made-up League/ }));
    await waitFor(() =>
      expect(urls.some((u) => u.includes(`/api/v1/yahoo/leagues/${YAHOO}/`))).toBe(true),
    );
    expect(screen.getByText("Made-up League")).toBeTruthy();
    expect(loadPlatform(store)).toBe("yahoo");
    expect(loadYahooChoice(store)?.leagueId).toBe(YAHOO);
    expect(loadChoice(store)).toBeNull();
    // Never a username: the server knows whose Yahoo account it is.
    expect(urls.some((u) => u.includes("user="))).toBe(false);
    expect(urls.filter((u) => u.includes("/api/v1/sleeper/"))).toEqual([]);
  });

  it("asks to connect Yahoo first, with the way there", async () => {
    await choose({ "/yahoo/leagues": answer(424, { detail: YAHOO_FIRST }) });
    const link = await screen.findByRole("link", { name: "Connect Yahoo" });
    expect(link.getAttribute("href")).toBe("/app/account/#yahoo");
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });

  it("offers to try again when Yahoo doesn't answer, and says so when there is no league", async () => {
    await choose({ "/yahoo/leagues": answer(503, { detail: "Yahoo is unavailable." }) });
    expect((await screen.findByRole("alert")).textContent).toBe(YAHOO_DOWN);
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
    cleanup();
    await choose({ "/yahoo/leagues": answer(200, []) });
    expect(await screen.findByText(/no football leagues this season/)).toBeTruthy();
  });

  it("keeps a Sleeper league beside it when switching back", async () => {
    switched(true);
    const store = new Store();
    store.setItem(
      "ontheclock.league.v1",
      JSON.stringify({ leagueId: "1180208371531350016", username: "me", name: "Sleepers" }),
    );
    saveYahooChoice(store, { leagueId: YAHOO, name: "Made-up League" });
    view(store, server({ "/yahoo/leagues": answer(200, LISTED) }).fetch);
    expect(screen.getByText("Sleepers")).toBeTruthy();
    await addLeague();
    fireEvent.click(await screen.findByRole("button", { name: /^Yahoo/ }));
    expect(document.querySelector(".otl-bar strong")?.textContent).toBe("Made-up League");
    fireEvent.click(screen.getByRole("button", { name: "Sleeper" }));
    expect(document.querySelector(".otl-bar strong")?.textContent).toBe("Sleepers");
  });
});

describe("under every tab of a Yahoo league", () => {
  function chosen(): Store {
    const store = new Store();
    saveYahooChoice(store, { leagueId: YAHOO, name: "Made-up League" });
    store.setItem("ontheclock.league.platform.v1", "yahoo");
    return store;
  }

  it("says where the data is from, and what our numbers leave out", async () => {
    switched(true);
    const format = { unmatched: ["Zed Nobody"], scoringNotRead: 2, status: "in_season" };
    view(chosen(), server({ "/format": answer(200, format) }).fetch);
    const from = screen.getByRole("link", { name: "Fantasy data provided by Yahoo Fantasy" });
    expect(from.getAttribute("href")).toBe("https://football.fantasysports.yahoo.com/f1/6288");
    expect(from.closest("footer")?.firstElementChild?.contains(from)).toBe(true);
    expect(await screen.findByText(/We have no numbers for Zed Nobody/)).toBeTruthy();
  });

  it("takes Yahoo's name for a league this device only knew by number", async () => {
    switched(true);
    const store = chosen();
    saveYahooChoice(store, { leagueId: YAHOO, name: "" });
    writeLeagueToSetup(store);
    const format = { name: "Made-up League", unmatched: [], scoringNotRead: 0 };
    const { urls, fetch } = server({ "/format": answer(200, format) });
    view(store, fetch);
    await waitFor(() =>
      expect(document.querySelector(".otl-bar strong")?.textContent).toBe("Made-up League"),
    );
    expect(loadYahooChoice(store)?.name).toBe("Made-up League");
    expect(loadSetup(store).source).toEqual({ kind: "yahoo", id: YAHOO, name: "Made-up League" });
    const formats = (): number => urls.filter((u) => u.endsWith("/format")).length;
    const asked = formats();
    await new Promise((done) => setTimeout(done, 50));
    // Naming it reads nothing again.
    expect(formats()).toBe(asked);
    // The account is told a number only.
    expect(JSON.stringify(deviceLeague(store))).not.toContain("Made-up");
  });

  it("leaves Your league alone when that is another league", () => {
    const store = chosen();
    const setup = { ...loadSetup(store), source: { kind: "espn", id: "12" } as const };
    saveSetup(store, setup);
    nameYahoo(store, YAHOO, "New Name");
    expect(loadYahooChoice(store)?.name).toBe("New Name");
    expect(loadSetup(store).source).toEqual({ kind: "espn", id: "12" });
    nameYahoo(store, "471000000042", "Other");
    expect(loadYahooChoice(store)).toMatchObject({ leagueId: YAHOO, name: "New Name" });
  });

  it("leads back to the account page when Yahoo took its permission back", async () => {
    switched(true);
    const again = answer(424, { detail: YAHOO_AGAIN });
    view(chosen(), server({ [YAHOO]: again, "/lineup": again, "/waivers": again }).fetch);
    const link = await screen.findByRole("link", { name: "Connect Yahoo" });
    expect(link.getAttribute("href")).toBe("/app/account/#yahoo");
  });

  it("offers no phone alerts, which read other leagues only", async () => {
    switched(true);
    const { urls, fetch } = server({});
    view(chosen(), fetch);
    fireEvent.click(screen.getByRole("button", { name: "Lineup" }));
    await waitFor(() => expect(urls.some((u) => u.endsWith("/lineup"))).toBe(true));
    expect(urls.some((u) => u.includes("/alerts"))).toBe(false);
  });

  it("names a few players and counts the rest", () => {
    const names = ["A One", "B Two", "C Three", "D Four", "E Five"];
    expect(leftOutText({ unmatched: [], scoringNotRead: 0 })).toBe("");
    expect(leftOutText({ unmatched: names.slice(0, 2), scoringNotRead: 0 })).toBe(
      "We have no numbers for A One and B Two, so they count as 0 here.",
    );
    expect(leftOutText({ unmatched: names, scoringNotRead: 1 })).toBe(
      "We have no numbers for A One, B Two, C Three and 2 more, so they count as 0 here. " +
        "1 scoring rule of your league isn't in our numbers.",
    );
  });
});

describe("the calls for a Yahoo league", () => {
  const read = (status: number, body?: unknown) => server({ "": answer(status, body) }).fetch;

  it("says to connect, in the server's two sentences and no others", async () => {
    const calls = (fetch: LeagueFetch) => [
      loadYahooLeagues(fetch, BASE, TOKEN),
      loadTransactions(fetch, BASE, TOKEN, "yahoo", YAHOO),
      loadPower(fetch, BASE, TOKEN, "yahoo", YAHOO),
      loadTradeLeague(fetch, BASE, TOKEN, "yahoo", YAHOO, "me"),
    ];
    for (const [detail, words] of [
      [YAHOO_AGAIN, YAHOO_AGAIN],
      [YAHOO_FIRST, YAHOO_FIRST],
      ["<b>else</b>", YAHOO_FIRST],
    ]) {
      for (const got of await Promise.all(calls(read(424, { detail })))) {
        expect(got).toEqual({ kind: "problem", message: words });
      }
    }
  });

  it("says that Yahoo isn't answering on every page, and keeps our own faults ours", async () => {
    const league = { platform: "yahoo", leagueId: YAHOO, username: "me" } as const;
    const calls = (fetch: LeagueFetch) => [
      loadLeagueAdvice(fetch, BASE, TOKEN, league),
      loadLineup(fetch, BASE, TOKEN, "yahoo", YAHOO, "me"),
      loadPower(fetch, BASE, TOKEN, "yahoo", YAHOO),
      loadTradeLeague(fetch, BASE, TOKEN, "yahoo", YAHOO, "me"),
    ];
    for (const detail of [
      "Yahoo is unavailable. Try again in a few minutes.",
      "Yahoo does not let us read leagues yet.",
    ]) {
      const all = await Promise.all(calls(read(503, { detail })));
      for (const got of all) {
        expect({ detail, at: all.indexOf(got), got }).toMatchObject({
          got: { message: YAHOO_DOWN },
        });
      }
    }
    for (const got of await Promise.all(calls(read(503, { detail: "Sleeper is unavailable" })))) {
      expect((got as { message: string }).message).toContain("Sleeper isn't answering");
    }
    for (const detail of ["busy", undefined]) {
      for (const got of await Promise.all(calls(read(503, { detail })))) {
        expect((got as { message: string }).message).toContain("(503)");
      }
    }
  });

  it("asks for the freshest news without naming anyone", async () => {
    const { urls, fetch } = server({});
    const league = { platform: "yahoo", leagueId: YAHOO, username: "me" } as const;
    const got = await loadLeagueAdvice(fetch, BASE, TOKEN, league, true);
    expect(urls).toEqual([`${BASE}/api/v1/yahoo/leagues/${YAHOO}/waivers?refresh=true`]);
    expect(got).toEqual({ kind: "problem", message: YAHOO_404 });
  });

  it("turns down a list or notes it can't read", async () => {
    const bad = await loadYahooLeagues(read(200, [{ leagueId: "1", name: "x" }]), BASE, TOKEN);
    expect(bad.kind).toBe("problem");
    expect(await loadYahooNotes(read(500), BASE, TOKEN, YAHOO)).toBeNull();
    expect(await loadYahooNotes(read(200, { unmatched: [1, "A B"] }), BASE, TOKEN, YAHOO)).toEqual({
      name: "",
      unmatched: ["A B"],
      scoringNotRead: 0,
    });
  });
});

describe("the saved Yahoo league", () => {
  it.each(["", "null", "5", "{", '{"leagueId":"12"}', '{"leagueId":"471.l.6288"}', '{"name":"x"}'])(
    "is nothing for %j",
    (raw) => {
      const store = new Store();
      store.setItem(YAHOO_CHOICE_KEY, raw);
      expect(loadYahooChoice(store)).toBeNull();
    },
  );

  it("goes with the person when they sign out", () => {
    const store = new Store();
    saveYahooChoice(store, { leagueId: YAHOO, name: "" });
    expect(chosenLeague(store, "yahoo")).toEqual({ leagueId: YAHOO, username: "me" });
    expect(chosenLeague(store, "espn")).toBeNull();
    clearSavedLeague(store, null);
    expect(chosenLeague(store, "yahoo")).toBeNull();
  });

  it("is what the prep pages are on, and Practice opens on it through Your league", () => {
    const store = new Store();
    saveYahooChoice(store, { leagueId: YAHOO, name: "x" });
    store.setItem("ontheclock.league.platform.v1", "yahoo");
    expect(leagueOnLeaguePage(store)).toEqual({ kind: "yahoo", id: YAHOO, name: "x" });
    expect(practiceHref("yahoo", YAHOO)).toBe("/app/practice/");
  });
});

describe("the words and links", () => {
  it("links to the league on Yahoo, and to nothing for an odd id", () => {
    expect(siteName("yahoo")).toBe("Yahoo");
    expect(platformLink("yahoo", YAHOO)).toBe("https://football.fantasysports.yahoo.com/f1/6288");
    for (const id of ["", "12", "471000000000", "471.l.6288", "47100000628a"]) {
      expect(platformLink("yahoo", id)).toBeNull();
    }
  });

  it("claims no test on Yahoo leagues", () => {
    const what = {
      tab: "lineup",
      platform: "yahoo",
      guillotine: false,
      weeklySource: "x",
    } as const;
    expect(howSureText(what)).toContain("Not tested on Yahoo leagues");
  });

  it("offers Connect in place of Try again", () => {
    render(<Problem what="this week" message={YAHOO_AGAIN} onRetry={() => undefined} />);
    expect(screen.getByRole("link", { name: "Connect Yahoo" })).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
  });
});

describe("Connect Yahoo on other pages", () => {
  const GO = "https://login.yahoo.test/oauth2/request_auth?state=1";
  const here = location.href;
  afterEach(() => {
    vi.restoreAllMocks();
    history.replaceState(null, "", here);
  });

  function press(path: string, got: ReturnType<typeof answer>, how: MouseEventInit = {}) {
    history.replaceState(null, "", path);
    const urls: string[] = [];
    vi.stubGlobal("fetch", (url: string) => {
      urls.push(url);
      return Promise.resolve(got);
    });
    const assign = vi.spyOn(location, "assign").mockImplementation(() => undefined);
    render(<ConnectYahoo />);
    const link = screen.getByRole("link", { name: "Connect Yahoo" });
    link.addEventListener("click", (event) => event.preventDefault());
    fireEvent.click(link, how);
    fireEvent.click(link, how); // a second press while it is on its way changes nothing
    return { urls, assign };
  }

  it.each([
    ["/app/league/", "league"],
    ["/app/scouting/", "account"],
  ])("goes to Yahoo at the first press on %s", async (path, back) => {
    const { urls, assign } = press(path, answer(200, { url: GO }));
    await waitFor(() => expect(assign).toHaveBeenCalledWith(GO));
    expect(assign).toHaveBeenCalledTimes(1);
    expect(urls).toHaveLength(1);
    expect(urls[0]).toMatch(new RegExp(`/api/v1/yahoo/account/connect\\?back=${back}$`));
  });

  it("goes to the account page when it can't be started, or the address is odd", async () => {
    for (const got of [answer(500), answer(401), answer(200, { url: "javascript:alert(1)" })]) {
      const { assign } = press("/app/league/", got);
      await waitFor(() => expect(assign).toHaveBeenCalledWith("/app/account/#yahoo"));
      cleanup();
      vi.restoreAllMocks();
    }
  });

  it("leaves a press for a new tab to the browser", () => {
    const { urls } = press("/app/league/", answer(200, { url: GO }), { ctrlKey: true });
    expect(urls).toHaveLength(0);
  });
});

describe("connecting on the account page", () => {
  const OFF = { available: true, connected: false, connectedAt: null };
  const ON = { available: true, connected: true, connectedAt: "2026-12-25T10:00:00Z" };
  const GO = "https://login.yahoo.test/oauth2/request_auth?state=1";

  function card(answers: Record<string, ReturnType<typeof answer>>, search = "") {
    const calls: string[] = [];
    const fetch: AccountFetch = (url, init) => {
      const call = `${init.method ?? "GET"} ${new URL(url).pathname.replace("/api/v1/yahoo", "")}`;
      calls.push(call);
      return Promise.resolve(answers[call] ?? answer(404));
    };
    const page: YahooWindow = { search, hash: "", go: vi.fn(), clean: vi.fn() };
    render(<YahooCard serverUrl={BASE} fetch={fetch} token={TOKEN} page={page} />);
    return { calls, page };
  }

  it("shows nothing while Yahoo is switched off or can't be asked about", async () => {
    for (const got of [answer(200, { ...OFF, available: false }), answer(500), answer(404)]) {
      const { calls } = card({ "GET /account": got });
      await waitFor(() => expect(calls).toHaveLength(1));
      await Promise.resolve();
      expect(screen.queryByText("Yahoo leagues")).toBeNull();
      cleanup();
    }
  });

  it("goes to Yahoo's own page", async () => {
    const { page } = card({
      "GET /account": answer(200, OFF),
      "POST /account/connect": answer(200, { url: GO }),
    });
    fireEvent.click(await screen.findByRole("button", { name: "Connect Yahoo" }));
    await waitFor(() => expect(page.go).toHaveBeenCalledWith(GO));
  });

  it("never leaves for an address that isn't a web page", async () => {
    const { page } = card({
      "GET /account": answer(200, OFF),
      "POST /account/connect": answer(200, { url: "javascript:alert(1)" }),
    });
    fireEvent.click(await screen.findByRole("button", { name: "Connect Yahoo" }));
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(page.go).not.toHaveBeenCalled();
  });

  it.each([
    ["cancelled", OFF, "alert", /nothing was connected/],
    ["expired", OFF, "alert", /took too long/],
    ["failed", OFF, "alert", /couldn't be connected/],
  ])("says how it went: %s", async (word, state, role, text) => {
    const { page } = card({ "GET /account": answer(200, state) }, `?yahoo=${word}`);
    expect((await screen.findByRole(role)).textContent).toMatch(text);
    await waitFor(() => expect(page.clean).toHaveBeenCalled());
  });

  it("says once that it is connected, right after connecting", async () => {
    const { page } = card({ "GET /account": answer(200, ON) }, "?yahoo=connected");
    expect(await screen.findByText(/Connected since Dec 25, 2026/)).toBeTruthy();
    expect(screen.queryByRole("status")).toBeNull();
    await waitFor(() => expect(page.clean).toHaveBeenCalled());
  });

  it("opens the League page on Yahoo's leagues", async () => {
    globalThis.localStorage.clear();
    card({ "GET /account": answer(200, ON) });
    const link = await screen.findByRole("link", { name: "Choose your league" });
    link.addEventListener("click", (event) => event.preventDefault());
    fireEvent.click(link);
    expect(loadPlatform(globalThis.localStorage)).toBe("yahoo");
    globalThis.localStorage.clear();
  });

  it("says nothing for a word it doesn't know", async () => {
    card({ "GET /account": answer(200, OFF) }, "?yahoo=<b>hi</b>");
    await screen.findByText("Yahoo leagues");
    expect(screen.queryByRole("status")).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("disconnects, and keeps the way back", async () => {
    const { calls } = card({
      "GET /account": answer(200, ON),
      "DELETE /account": answer(200, OFF),
    });
    expect(await screen.findByText(/Connected since Dec 25, 2026/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Disconnect Yahoo" }));
    expect((await screen.findByRole("status")).textContent).toContain("deleted");
    expect(calls).toContain("DELETE /account");
    expect(screen.getByRole("button", { name: "Connect Yahoo" })).toBeTruthy();
  });

  it("still offers to delete the marks when Yahoo ended the connection itself", async () => {
    const { calls } = card({
      "GET /account": answer(200, { ...OFF, savedMarks: 2 }),
      "DELETE /account": answer(200, OFF),
    });
    expect(await screen.findByText(/we still keep 2 marks you made/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Connect Yahoo" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Delete my marks" }));
    expect((await screen.findByRole("status")).textContent).toContain("deleted");
    expect(calls).toContain("DELETE /account");
    expect(screen.queryByText(/we still keep/)).toBeNull();
  });

  it("has the leagues counted again after connecting and after disconnecting", async () => {
    // Found on Sleeper, none chosen yet: forgetting them asked for the username all over again.
    const store = globalThis.localStorage;
    const count = (kept: object) => store.setItem(COUNT_KEY, JSON.stringify(kept));
    const at = Date.now();
    count({ n: 2, at, sites: { sleeper: 2 } });
    card({ "GET /account": answer(200, ON) }, "?yahoo=cancelled");
    await screen.findByText(/Connected since/);
    expect(countIsOld(store, at)).toBe(false);
    cleanup();
    card(
      { "GET /account": answer(200, ON), "DELETE /account": answer(200, OFF) },
      "?yahoo=connected",
    );
    await waitFor(() => expect(countIsOld(store, at)).toBe(true));
    expect(hasSeveral(store)).toBe(true);
    count({ n: 4, at, sites: { sleeper: 2, yahoo: 2 } });
    fireEvent.click(await screen.findByRole("button", { name: "Disconnect Yahoo" }));
    await waitFor(() => expect(readCount(store)).toEqual({ n: 2, at: 0, sites: { sleeper: 2 } }));
  });

  it("takes the league off every page of this browser, and goes back to the one before it", async () => {
    const store = globalThis.localStorage;
    store.clear();
    saveChoice(store, { leagueId: "1180208371531350016", username: "me", name: "Home" });
    rememberYahoo(store, { leagueId: YAHOO, name: "Made-up League" });
    rememberPlatform(store, "yahoo");
    rememberFacts(store, `yahoo:${YAHOO}`, { dateMs: null, readAt: null, drafted: true });
    expect(store.getItem(SETUP_KEY)).toContain("Made-up League");
    // What the prep pages kept of the league's last read goes too; a Sleeper league's stays.
    const yahooRead = { source: { kind: "yahoo", id: YAHOO } } as const;
    rememberRead(store, yahooRead, false);
    rememberRead(store, { source: { kind: "sleeper", id: "1180208371531350016" } }, false);
    expect(store.getItem(LAST_READ_KEY)).toContain(YAHOO);
    const draft = { name: "Made-up League", draftId: null, start: 1, onNow: false };
    const home = { ...draft, platform: "sleeper", leagueId: "1180208371531350016", name: "Home" };
    store.setItem(
      DRAFTS_KEY,
      JSON.stringify({ at: 1, drafts: [{ ...draft, platform: "yahoo", leagueId: YAHOO }, home] }),
    );
    store.setItem(KIND_KEY, JSON.stringify({ [`yahoo:${YAHOO}`]: true, "espn:1": true }));
    const lines = {
      "ontheclock.league.odds-team.v1": [{ [YAHOO]: 3, "12": 4 }, '{"12":4}'],
      "ontheclock.league.rivalry-team.v1": [{ [YAHOO]: 3 }, "{}"],
      "ontheclock.league.chance.v1": [
        { [`yahoo|${YAHOO}||1`]: {}, "espn|1||1": {} },
        '{"espn|1||1":{}}',
      ],
      "ontheclock.league.done.v1": [
        [{ platform: "yahoo" }, { platform: "espn" }],
        '[{"platform":"espn"}]',
      ],
    } as const;
    for (const [key, [kept]] of Object.entries(lines)) store.setItem(key, JSON.stringify(kept));
    card({ "GET /account": answer(200, ON), "DELETE /account": answer(200, OFF) });
    fireEvent.click(await screen.findByRole("button", { name: "Disconnect Yahoo" }));
    await screen.findByRole("status");
    expect(JSON.stringify(store)).not.toContain("Made-up League");
    expect(JSON.stringify(store)).not.toContain(YAHOO);
    expect(readDrafts(store)?.drafts).toEqual([home]);
    expect(store.getItem(KIND_KEY)).toBe('{"espn:1":true}');
    for (const [key, [, left]] of Object.entries(lines)) expect(store.getItem(key)).toBe(left);
    expect(loadPlatform(store)).toBe("sleeper");
    expect(loadSetupWithLeague(store).source).toMatchObject({ kind: "sleeper", name: "Home" });
    expect(Object.keys(JSON.parse(store.getItem(LAST_READ_KEY) ?? "{}") as object)).toEqual([
      "sleeper:1180208371531350016",
    ]);
    store.clear();
  });

  it("leaves a Sleeper league's settings alone", async () => {
    const store = globalThis.localStorage;
    store.clear();
    rememberSleeper(store, { leagueId: "1180208371531350016", username: "me", name: "Home" });
    const before = store.getItem(SETUP_KEY);
    card({ "GET /account": answer(200, ON), "DELETE /account": answer(200, OFF) });
    fireEvent.click(await screen.findByRole("button", { name: "Disconnect Yahoo" }));
    await screen.findByRole("status");
    expect(store.getItem(SETUP_KEY)).toBe(before);
    store.clear();
  });

  it("can be pressed again after coming Back from Yahoo's page", async () => {
    card({ "GET /account": answer(200, OFF), "POST /account/connect": answer(200, { url: GO }) });
    fireEvent.click(await screen.findByRole("button", { name: "Connect Yahoo" }));
    await screen.findByRole("button", { name: "One moment…" });
    // The browser brings the page back as it was left, with the button still waiting.
    fireEvent(window, Object.assign(new Event("pageshow"), { persisted: true }));
    const again = await screen.findByRole("button", { name: "Connect Yahoo" });
    expect(again).toHaveProperty("disabled", false);
  });

  it("says when disconnecting failed, and stays connected", async () => {
    card({ "GET /account": answer(200, ON), "DELETE /account": answer(500) });
    fireEvent.click(await screen.findByRole("button", { name: "Disconnect Yahoo" }));
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Disconnect Yahoo" })).toBeTruthy();
  });
});
