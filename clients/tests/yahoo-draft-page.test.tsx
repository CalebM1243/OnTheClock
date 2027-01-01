// The Draft page for a chosen Yahoo league (#1507). Made-up league.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { SleeperUserLeague, YahooSetupOut } from "../src/core/api.gen";
import { App } from "../src/dashboard/app";
import type { TextStore } from "../src/dashboard/remembered";
import { readYahooNight } from "../src/dashboard/yahoo-night";
import { savePlatform, saveYahooChoice } from "../src/league/load";
import { YAHOO_PASTED, YAHOO_PASTED_CHOOSE } from "../src/league/pasted";
import { loadSetup, saveSetup } from "../src/site/league-setup";
import { loadReady } from "../src/site/ready";

const DAY = 86_400_000;
/** Noon, so that "a day and a minute from now" is tomorrow: run just before midnight it
 * was two days on. */
const NOW = new Date(2026, 11, 20, 12).getTime();

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: NOW });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const ID = "461000006288";
const TOKEN = "league-token-0123456789";

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

const answer = (
  change: Partial<YahooSetupOut["league"]> = {},
  status: YahooSetupOut["status"] = "pre_draft",
): YahooSetupOut => ({
  teamName: null,
  leagueName: "Made Up League",
  status,
  unread: [],
  scoringNotRead: 0,
  league: {
    teams: 12,
    lineup: "1qb",
    scoring: "half",
    bench: 6,
    flex: 1,
    tePremium: 0,
    kicker: true,
    slots: { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, K: 1, DEF: 1, BN: 6 },
    passTd: 4,
    defenders: 0,
    draftType: "snake",
    reversalRound: 0,
    formatName: "",
    slot: 3,
    budget: 200,
    maxKeepers: null,
    draftDate: Date.now() + DAY + 60_000,
    drafted: status !== "pre_draft",
    scoringLeftOut: [],
    catchPoints: null,
    leagueTeams: null,
    leagueBudget: null,
    ...change,
  },
});

function chosen(): Store {
  const store = new Store();
  store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
  savePlatform(store, "yahoo");
  saveYahooChoice(store, { leagueId: ID, name: "Made Up League" });
  return store;
}

function open(
  status: number,
  body: unknown,
  store = chosen(),
  sleeper: readonly SleeperUserLeague[] | null = null,
) {
  const asked: string[] = [];
  const fetch = (url: string) => {
    asked.push(url);
    return Promise.resolve({ status, json: () => Promise.resolve(body) });
  };
  render(
    <App
      serverUrl="https://draft.example"
      storage={store}
      leagueId={null}
      leagueUser={sleeper === null ? null : "me"}
      loadLeagues={() => Promise.resolve({ kind: "ok", leagues: sleeper ?? [] })}
      loadYahoo={(id, name, token) =>
        readYahooNight(
          {
            fetch,
            serverUrl: "https://draft.example",
            token,
            storage: store,
            now: Date.now,
          },
          id,
          name,
        )
      }
      createClient={() => ({
        start: () => undefined,
        retry: () => undefined,
        stop: () => undefined,
        online: () => undefined,
        offline: () => undefined,
      })}
    />,
  );
  return { store, asked };
}

const text = () => document.body.textContent ?? "";
const card = () => screen.findByRole("heading", { name: "Made Up League" });
const cant = "We can't follow Yahoo drafts live yet.";

describe("the Draft page with a Yahoo league before its draft", () => {
  it("counts down, says the spot and offers practice, with one read", async () => {
    const { asked, store } = open(200, answer());
    await card();
    expect(screen.getByRole("timer").textContent).toContain("1");
    expect(text()).toContain("Starts ");
    expect(text()).toContain("You pick 3rd of 12");
    expect(text()).toContain(cant);
    expect(screen.getByRole("link", { name: "Practice this draft" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Cheat sheet" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Enter picks by hand" }).getAttribute("href")).toBe(
      "/app/practice/#by-hand",
    );
    expect(screen.queryByRole("button", { name: "Open the draft" })).toBeNull();
    expect(screen.getByText("Fantasy data provided by Yahoo Fantasy")).toBeTruthy();
    expect(screen.getByText("Follow a different draft")).toBeTruthy();
    expect(text()).not.toContain("Choose your league");
    expect(asked).toEqual([`https://draft.example/api/v1/yahoo/leagues/${ID}/setup`]);
    expect(loadSetup(store).source).toMatchObject({ kind: "yahoo", id: ID });
    expect(loadReady(store).facts[`yahoo:${ID}`]?.drafted).toBe(false);
  });

  it("leaves out a spot and a date Yahoo didn't give", async () => {
    open(200, answer({ slot: null, draftDate: null }));
    await card();
    expect(text()).not.toContain("You pick");
    expect(text()).toContain("The date shows here once it is set on Yahoo.");
  });

  it("keeps a spot typed on the prep pages until Yahoo names one", async () => {
    const store = chosen();
    saveSetup(store, { ...loadSetup(store), source: { kind: "yahoo", id: ID }, slot: 7 });
    open(200, answer({ slot: null }), store);
    await card();
    expect(text()).toContain("You pick 7th of 12");
  });

  it("says an auction is one", async () => {
    open(200, answer({ draftType: "auction", slot: null }));
    await card();
    expect(text()).toContain("Auction draft");
  });

  it("says a draft is running, with no button to an empty page", async () => {
    open(200, answer({}, "drafting"));
    await card();
    expect(text()).toContain("Your draft is running.");
    expect(text()).toContain(cant);
    expect(screen.queryByRole("button", { name: "Open the draft" })).toBeNull();
  });
});

describe("the Draft page with a Yahoo league after its draft", () => {
  it("says the draft is done and leads to the week", async () => {
    open(200, answer({}, "in_season"));
    await card();
    expect(text()).toContain("Your draft is done");
    expect(screen.getByRole("link", { name: "See your week" })).toBeTruthy();
    expect(text()).not.toContain("Choose your league");
  });

  it("gets the season-over card after the season", async () => {
    open(200, answer({}, "complete"));
    await card();
    expect(text()).toContain("This season is over");
    expect(screen.getByRole("link", { name: "See the season recap" })).toBeTruthy();
  });
});

describe("the Draft page when Yahoo can't be read", () => {
  it.each([
    [424, { detail: "Connect your Yahoo account first." }, "Connect Yahoo again"],
    [503, { detail: "Yahoo is unavailable." }, "Open your league"],
  ])("on a %i keeps to the league", async (status, body, button) => {
    open(status, body);
    await card();
    expect(screen.getByRole("link", { name: button })).toBeTruthy();
    expect(text()).not.toContain("Choose your league");
  });

  it("sends a person whose Yahoo wants connecting to the account page's Yahoo part", async () => {
    open(424, { detail: "Yahoo no longer lets us read your leagues. Connect Yahoo again." });
    await card();
    const link = screen.getByRole("link", { name: "Connect Yahoo again" });
    expect(link.getAttribute("href")).toBe("/app/account/#yahoo");
  });

  it("offers a Sleeper draft still to come first", async () => {
    open(200, answer(), chosen(), [
      {
        leagueId: "1180000000000000001",
        name: "Family League",
        teams: 12,
        guillotine: false,
        status: "pre_draft",
        draftId: "900001",
        draftStart: Date.now() + DAY,
        season: "2027",
        previousLeagueId: null,
        formatName: "",
        lastSeason: false,
      },
    ]);
    await screen.findByRole("heading", { name: "Family League" });
    expect(screen.queryByText(cant)).toBeNull();
  });

  it("is the page as for anyone where Yahoo leagues aren't offered", async () => {
    const { asked } = open(404, { detail: "Yahoo leagues are not available here." });
    await waitFor(() => expect(asked).toHaveLength(1));
    await screen.findByRole("button", { name: "Follow the draft" });
    expect(screen.queryByRole("heading", { name: "Made Up League" })).toBeNull();
  });
});

describe("the Draft page of someone whose league is not a Yahoo one", () => {
  it.each(["sleeper", "espn"] as const)(
    "asks nothing about Yahoo for a %s league, even with a Yahoo league kept",
    async (platform) => {
      const store = chosen();
      savePlatform(store, platform);
      const { asked } = open(200, answer(), store);
      await screen.findByRole("button", { name: "Follow the draft" });
      await new Promise((done) => setTimeout(done, 30));
      expect(asked).toEqual([]);
      expect(text()).not.toContain("Yahoo");
    },
  );

  it("asks nothing about Yahoo when no league was ever chosen", async () => {
    const store = new Store();
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    const { asked } = open(200, answer(), store);
    await screen.findByRole("button", { name: "Follow the draft" });
    await new Promise((done) => setTimeout(done, 30));
    expect(asked).toEqual([]);
    expect(text()).not.toContain("Yahoo");
  });

  it("keeps the old words for a pasted Yahoo link", async () => {
    const store = new Store();
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    open(200, answer(), store);
    const box = await screen.findByRole("textbox", { name: /draft|link/i });
    fireEvent.input(box, {
      target: { value: "https://football.fantasysports.yahoo.com/f1/6288" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Follow the draft" }));
    expect((await screen.findByRole("alert")).textContent).toContain(YAHOO_PASTED.message);
  });
});

describe("a Yahoo link pasted on the Draft page", () => {
  it("is sent to the League page to be chosen", async () => {
    open(200, answer());
    await card();
    const box = screen.getByRole("textbox", { name: /draft|link/i });
    fireEvent.input(box, {
      target: { value: "https://football.fantasysports.yahoo.com/f1/6288" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Follow the draft" }));
    expect((await screen.findByRole("alert")).textContent).toContain(YAHOO_PASTED_CHOOSE.message);
    expect(text()).not.toContain(YAHOO_PASTED.message);
  });
});
