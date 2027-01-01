/** A league that hasn't drafted (issue #954): Lineup, Waivers and Trades lead to its draft
 * (or say the season is over, or that it starts with week 1) instead of an error. */
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { espnState, readState, STATE_TIMEOUT_MS } from "../src/league/draft-state";
import { DRAFT_GATED } from "../src/league/DraftGate";
import { LeagueApp } from "../src/league/LeagueApp";
import { ESPN_CHOICE_KEY, saveChoice, savePlatform, type LeagueFetch } from "../src/league/load";
import type { TextStore } from "../src/dashboard/remembered";
import { startOn } from "./more-tabs";

afterEach(cleanup);

const TOKEN = "league-token-0123456789";
const LEAGUE = "1180208371531350016";

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

const reply = (status: number, body: unknown = {}) =>
  Promise.resolve({ status, json: () => Promise.resolve(body) });

function sleeperStore(): Store {
  const store = new Store();
  saveChoice(store, { leagueId: LEAGUE, username: "me", name: "Office" });
  store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
  return store;
}

/** A server whose league state is `format`; every other answer is what `rest` says. */
function server(format: unknown, rest = 409) {
  const urls: string[] = [];
  const fetch: LeagueFetch = (url) => {
    urls.push(url);
    if (url.endsWith("/format")) return reply(200, format);
    // What the server says before the season begins.
    return reply(rest, rest === 409 ? { detail: "this league is not playing this season" } : {});
  };
  return { urls, fetch };
}

function open(tab: string, store: Store, fetch: LeagueFetch) {
  return render(
    <LeagueApp
      serverUrl="https://x.test"
      storage={store}
      fetch={fetch}
      now={() => 0}
      tabHistory={startOn(tab)}
    />,
  );
}

const asked = (urls: string[], tab: string) => urls.some((u) => u.includes(`/${tab}`));

describe("reading a league's state", () => {
  it("knows the four states Sleeper has and nothing else", () => {
    const known = (status: unknown, more = {}) => readState({ status, draftId: "55", ...more });
    expect(known("pre_draft")?.state).toEqual({ kind: "pre-draft", draftId: "55" });
    expect(known("drafting")?.state).toEqual({ kind: "drafting", draftId: "55" });
    expect(known("in_season")?.state).toEqual({ kind: "drafted" });
    expect(known("complete")?.state).toEqual({ kind: "over" });
    for (const odd of [null, "soon", 4, ["pre_draft"]]) expect(known(odd)).toBeNull();
    expect(readState(null)).toBeNull();
    expect(readState("pre_draft")).toBeNull();
  });

  it("takes a draft id only when it is a number", () => {
    for (const odd of [null, "x9", 55, "9".repeat(30), ""]) {
      expect(readState({ status: "pre_draft", draftId: odd })?.state).toEqual({
        kind: "pre-draft",
        draftId: null,
      });
    }
  });

  it("keeps a league with players (a dynasty rookie draft) as a league in play", () => {
    for (const status of ["pre_draft", "drafting"]) {
      expect(readState({ status, draftId: "5", hasPlayers: true })?.state.kind).toBe("drafted");
      expect(readState({ status, draftId: "5", hasPlayers: false })?.state.kind).not.toBe(
        "drafted",
      );
      expect(readState({ status, draftId: "5", hasPlayers: null })?.state.kind).not.toBe("drafted");
    }
  });

  it("tells an ESPN league from its kept read, and guesses nothing", () => {
    const kept = { seasonOver: false, drafted: false } as never;
    expect(espnState(kept)).toEqual({ kind: "pre-draft", draftId: null });
    expect(espnState({ seasonOver: false, drafted: true } as never)).toBeNull();
    expect(espnState({ seasonOver: false, drafted: null } as never)).toBeNull();
    expect(espnState({ seasonOver: true, drafted: false } as never)).toBeNull();
    expect(espnState(undefined)).toBeNull();
  });

  it("gates the four tabs", () => {
    expect([...DRAFT_GATED].sort()).toEqual(["lineup", "trade", "waivers", "week"]);
  });
});

describe("the first tab until the draft", () => {
  it("is Your league, in the tab, the title and the browser, and leads to practice", async () => {
    const { fetch } = server({ status: "pre_draft", draftId: "9001", hasPlayers: false });
    open("week", sleeperStore(), fetch);
    await screen.findByRole("heading", { name: "Not drafted yet" });
    screen.getByRole("heading", { level: 1, name: "Your league" });
    screen.getByRole("button", { name: "Your league" });
    expect(screen.queryByRole("button", { name: "This week" })).toBeNull();
    await waitFor(() => expect(document.title).toBe("Your league · League · Handcuff"));
    const row = screen.getByRole("link", { name: /Not drafted yet/ });
    expect(row.getAttribute("href")).toBe("/app/");
    const practice = screen.getByRole("link", { name: "Practice this draft" });
    expect(practice.getAttribute("href")).toBe(`/app/practice/?league=${LEAGUE}`);
    expect(screen.getByRole("link", { name: "League rules" }).getAttribute("href")).toBe(
      "#league-rules",
    );
  });

  it("keeps its name when a page under More opens first", async () => {
    const { fetch } = server({ status: "pre_draft", draftId: "9001", hasPlayers: false });
    open("league-history", sleeperStore(), fetch);
    expect(await screen.findByRole("button", { name: "Your league" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "This week" })).toBeNull();
    cleanup();
    // A state the server can't say: the season's name stays.
    const unknown = server({});
    open("league-history", sleeperStore(), unknown.fetch);
    await waitFor(() => expect(asked(unknown.urls, "format")).toBe(true));
    await act(() => Promise.resolve());
    expect(screen.getByRole("button", { name: "This week" })).toBeTruthy();
  });

  it("says the draft is on while it is, with the way into it only", async () => {
    const { fetch } = server({ status: "drafting", draftId: "9002" });
    open("week", sleeperStore(), fetch);
    await screen.findByText("Draft on now");
    const go = screen.getByRole("link", { name: "Go to your draft" });
    expect(go.getAttribute("href")).toBe("/app/?draft=9002");
    expect(screen.queryByRole("link", { name: "Practice this draft" })).toBeNull();
  });

  it("leaves the follow link out when Sleeper names no draft", async () => {
    const { fetch } = server({ status: "pre_draft", draftId: null });
    open("week", sleeperStore(), fetch);
    expect(await screen.findByRole("link", { name: "Practice this draft" })).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Follow this league's draft" })).toBeNull();
  });

  it("is This week again after the draft, without a reload", async () => {
    let status = "drafting";
    let now = 0;
    const urls: string[] = [];
    const fetch: LeagueFetch = (url) => {
      urls.push(url);
      return url.endsWith("/format") && status !== "down"
        ? reply(200, { status, draftId: "9002" })
        : reply(503);
    };
    render(
      <LeagueApp
        serverUrl="https://x.test"
        storage={sleeperStore()}
        fetch={fetch}
        now={() => now}
        tabHistory={startOn("lineup")}
      />,
    );
    await screen.findByRole("button", { name: "Your league" });
    const back = (): void => void document.dispatchEvent(new Event("visibilitychange"));
    const reads = () => urls.filter((u) => u.endsWith("/format")).length;
    const before = reads();
    back();
    expect(reads()).toBe(before); // just read
    now = 60_000;
    status = "down";
    back();
    await waitFor(() => expect(reads()).toBe(before + 1));
    screen.getByRole("button", { name: "Your league" });
    status = "in_season";
    back();
    await screen.findByRole("button", { name: "This week" });
    await waitFor(() => expect(asked(urls, "lineup")).toBe(true));
    expect(screen.queryByText("Your lineup opens after your draft")).toBeNull();
  });

  // Sleeper's word for the playoffs is not one the server passes on: its state is null.
  it.each(["in_season", null])("is the off-season page after the last week (%s)", async (was) => {
    const HOUR = 60 * 60_000;
    let status = was;
    let now = 0;
    const urls: string[] = [];
    const fetch: LeagueFetch = (url) => {
      urls.push(url);
      return url.endsWith("/format") && status !== "down"
        ? reply(200, { status, draftId: "9002" })
        : reply(503);
    };
    render(
      <LeagueApp
        serverUrl="https://x.test"
        storage={sleeperStore()}
        fetch={fetch}
        now={() => now}
        tabHistory={startOn("lineup")}
      />,
    );
    await waitFor(() => expect(asked(urls, "lineup")).toBe(true));
    const back = (): void => void document.dispatchEvent(new Event("visibilitychange"));
    const reads = () => urls.filter((u) => u.endsWith("/format")).length;
    await waitFor(() => expect(reads()).toBeGreaterThan(0));
    await new Promise((r) => setTimeout(r));
    const before = reads();
    now = HOUR - 1;
    back();
    expect(reads()).toBe(before); // a league in season is not asked about at every look
    now = HOUR;
    status = "down";
    back();
    await waitFor(() => expect(reads()).toBe(before + 1));
    expect(screen.queryByText("This season is over")).toBeNull();
    status = "complete";
    back();
    await screen.findByText("This season is over");
  });
});

describe.each([
  ["lineup", "Your lineup opens after your draft"],
  ["waivers", "Waivers open after your draft"],
  ["trade", "Trades open after your draft"],
])("the %s tab of a league that hasn't drafted", (tab, title) => {
  it("says when it opens and leads to the draft, with nothing asked of the tab", async () => {
    const { urls, fetch } = server({ status: "pre_draft", draftId: "9001", hasPlayers: false });
    open(tab, sleeperStore(), fetch);
    await screen.findByRole("heading", { name: title });
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
    expect(asked(urls, "lineup") || asked(urls, "waivers") || asked(urls, "trade")).toBe(false);
    const way = screen.getByRole("link", { name: "Go to your draft" });
    expect(way.getAttribute("href")).toBe("/app/");
  });

  it("says the draft is on while it is", async () => {
    const { fetch } = server({ status: "drafting", draftId: "9002" });
    open(tab, sleeperStore(), fetch);
    await screen.findByRole("heading", { name: title });
    await screen.findByText(/Your draft is on now\./);
  });

  it("says the season is over, with no error", async () => {
    const { urls, fetch } = server({ status: "complete", draftId: "9003" });
    open(tab, sleeperStore(), fetch);
    await screen.findByText("This season is over");
    expect(screen.getByRole("button", { name: "Go to Off-season" })).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(asked(urls, "lineup") || asked(urls, "waivers") || asked(urls, "trade")).toBe(false);
  });

  it("shows a dynasty league with full rosters as before", async () => {
    const { urls, fetch } = server({ status: "pre_draft", draftId: "9004", hasPlayers: true });
    open(tab, sleeperStore(), fetch);
    await waitFor(() =>
      expect(asked(urls, "lineup") || asked(urls, "waivers") || asked(urls, "trade")).toBe(true),
    );
    expect(screen.queryByText(title)).toBeNull();
  });

  it("shows the tab as before when the league's state can't be read", async () => {
    for (const format of [null, { status: "odd" }, { nothing: true }]) {
      cleanup();
      const { urls, fetch } = server(format);
      open(tab, sleeperStore(), fetch);
      await waitFor(() =>
        expect(asked(urls, "lineup") || asked(urls, "waivers") || asked(urls, "trade")).toBe(true),
      );
    }
  });

  it("says a drafted league's season starts with week 1, calmly, with nothing to retry", async () => {
    const { fetch } = server({ status: "in_season", draftId: "9005" }, 409);
    open(tab, sleeperStore(), fetch);
    await screen.findByText("Your season starts with week 1. This page opens then.");
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.queryByRole("button", { name: /Try again|Look again/ })).toBeNull();
  });

  it("still shows a real failure with a way to try again", async () => {
    const { fetch } = server({ status: "in_season", draftId: "9006" }, 503);
    open(tab, sleeperStore(), fetch);
    await screen.findByRole("alert");
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
  });
});

describe("an ESPN league that hasn't drafted", () => {
  function espnStore(): Store {
    const store = new Store();
    savePlatform(store, "espn");
    store.setItem(ESPN_CHOICE_KEY, "4455");
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    return store;
  }
  const kept = (drafted: boolean | null, readAt = new Date().toISOString()) => ({
    leagueId: "4455",
    name: "ESPN league",
    season: 2026,
    readAt,
    teams: 10,
    slots: {},
    guillotine: false,
    seasonOver: false,
    drafted,
  });
  const espnServer = (drafted: boolean | null, readAt?: string) => {
    const urls: string[] = [];
    const fetch: LeagueFetch = (url) => {
      urls.push(url);
      return url.endsWith("/api/v1/espn/leagues")
        ? reply(200, [kept(drafted, readAt)])
        : reply(409);
    };
    return { urls, fetch };
  };

  it("links practice to the ESPN league that is chosen, not the first one", async () => {
    const store = espnStore();
    store.setItem(ESPN_CHOICE_KEY, "7788");
    const fetch: LeagueFetch = (url) =>
      url.endsWith("/api/v1/espn/leagues")
        ? reply(200, [kept(false), { ...kept(false), leagueId: "7788" }])
        : reply(409);
    open("week", store, fetch);
    const link = await screen.findByRole("link", { name: "Practice this draft" });
    expect(link.getAttribute("href")).toBe("/app/practice/?espn=7788");
  });

  it("gets the card without a follow link, and no extension complaint", async () => {
    const { fetch } = espnServer(false);
    open("week", espnStore(), fetch);
    await screen.findByText("Not drafted yet");
    expect(screen.queryByRole("link", { name: "Follow this league's draft" })).toBeNull();
    // Practice opens on this ESPN league (#996).
    expect(screen.getByRole("link", { name: "Practice this draft" }).getAttribute("href")).toBe(
      "/app/practice/?espn=4455",
    );
  });

  it("says it as of the read when the read is more than a week old (issue #997)", async () => {
    const old = new Date(Date.now() - 9 * 24 * 3600 * 1000).toISOString();
    const { fetch } = espnServer(false, old);
    open("week", espnStore(), fetch);
    await screen.findByText("Not drafted yet");
    expect(screen.queryByText("Your draft hasn't happened yet")).toBeNull();
  });

  it("closes the other tabs until the draft too", async () => {
    const { urls, fetch } = espnServer(false);
    open("lineup", espnStore(), fetch);
    await screen.findByRole("heading", { name: "Your lineup opens after your draft" });
    screen.getByRole("button", { name: "Your league" });
    expect(screen.queryByRole("alert")).toBeNull();
    expect(asked(urls, "lineup")).toBe(true); // read beside the league's state (#1008)
  });

  it("keeps today's text when the kept data can't say", async () => {
    for (const drafted of [null, true]) {
      cleanup();
      const { urls, fetch } = espnServer(drafted);
      open("lineup", espnStore(), fetch);
      await waitFor(() => expect(asked(urls, "lineup")).toBe(true));
      expect(screen.queryByText("Your draft hasn't happened yet")).toBeNull();
    }
  });
});

describe("the recap button", () => {
  it("opens the recap page", async () => {
    const { fetch } = server({ status: "complete" });
    open("week", sleeperStore(), fetch);
    fireEvent.click(await screen.findByRole("button", { name: "See the season recap" }));
    await waitFor(() => expect(screen.queryByText("This season is over")).toBeNull());
  });
});

describe("what a 409 says", () => {
  const SEASON_OVER = "This league's season ended after week 14. The pages under More still work.";
  const REOPEN =
    "The NFL week has moved on since this league was read: open it on ESPN again (with the extension) to see this week.";
  const BEFORE = "Your season starts with week 1. This page opens then.";
  const detailed = (detail: string | null) => (url: string) =>
    url.endsWith("/format")
      ? reply(200, { status: "in_season", draftId: "1" })
      : reply(409, detail === null ? {} : { detail });

  it.each(["lineup", "waivers", "trade"])(
    "shows the server's own words on %s, not the week 1 sentence",
    async (tab) => {
      for (const detail of [SEASON_OVER, REOPEN]) {
        cleanup();
        open(tab, sleeperStore(), detailed(detail));
        await screen.findByText(detail);
        expect(screen.queryByText(BEFORE)).toBeNull();
      }
    },
  );

  it.each(["lineup", "waivers", "trade"])(
    "keeps a way forward on %s unless the season is over",
    async (tab) => {
      open(tab, sleeperStore(), detailed(REOPEN));
      await screen.findByText(REOPEN);
      expect(screen.getAllByRole("button", { name: /Look again|Try again/ })).toHaveLength(1);
      cleanup();
      open(tab, sleeperStore(), detailed(SEASON_OVER));
      await screen.findByText(SEASON_OVER);
      expect(screen.queryByRole("button", { name: /Look again|Try again/ })).toBeNull();
    },
  );

  it.each([
    ["lineup", "lineup advice is for the regular season"],
    ["waivers", "waiver advice is for the regular season"],
    ["trade", "trades are analyzed in the regular season"],
    ["trade", "this league is not playing this season"],
    ["trade", "trade ideas are for the current regular season"],
  ])("says week 1 calmly on %s only for the server's before-season words", async (tab, detail) => {
    open(tab, sleeperStore(), detailed(detail));
    await screen.findByText(BEFORE);
    expect(screen.queryByRole("button", { name: /Look again|Try again/ })).toBeNull();
  });

  it.each(["lineup", "waivers", "trade"])(
    "shows the dated week 1 sentence as the server says it on %s, calmly",
    async (tab) => {
      const dated = "Your season starts with week 1. The first game is Thursday, September 9.";
      open(tab, sleeperStore(), detailed(dated));
      await screen.findByText(dated);
      expect(screen.queryByText(BEFORE)).toBeNull();
      expect(screen.queryByRole("button", { name: /Look again|Try again/ })).toBeNull();
    },
  );

  it("ignores a detail over 300 characters", async () => {
    const long = "x".repeat(301);
    open("waivers", sleeperStore(), detailed(long));
    await screen.findByText(/isn't ready yet/);
    expect(screen.queryByText(long)).toBeNull();
    cleanup();
    const fits = "y".repeat(300);
    open("waivers", sleeperStore(), detailed(fits));
    await screen.findByText(fits);
  });

  it("does not say week 1 when the server gave no reason", async () => {
    open("waivers", sleeperStore(), detailed(null));
    await screen.findByText(/isn't ready yet/);
    expect(screen.queryByText(BEFORE)).toBeNull();
  });
});

describe("a slow league-state read", () => {
  it("costs the tab no more than a few seconds, then it loads as before", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    try {
      const urls: string[] = [];
      const fetch: LeagueFetch = (url, init) => {
        urls.push(url);
        if (!url.endsWith("/format")) return reply(503);
        // The state read never answers; only giving up (the abort) ends it.
        return new Promise((_, reject) =>
          init.signal?.addEventListener("abort", () => reject(new Error("aborted"))),
        );
      };
      open("lineup", sleeperStore(), fetch);
      expect(await screen.findByText("Reading the league…")).toBeTruthy();
      await vi.advanceTimersByTimeAsync(STATE_TIMEOUT_MS + 100);
      await screen.findByRole("alert");
      expect(urls.some((u) => u.endsWith("/lineup") || u.includes("/lineup?"))).toBe(true);
      expect(STATE_TIMEOUT_MS).toBeLessThanOrEqual(3_000);
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("a slow ESPN league list", () => {
  it("costs the tab no more than a few seconds, then it loads as before", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    try {
      const store = new Store();
      savePlatform(store, "espn");
      store.setItem(ESPN_CHOICE_KEY, "4455");
      store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
      const urls: string[] = [];
      const fetch: LeagueFetch = (url, init) => {
        urls.push(url);
        if (url.includes("/lineup")) return reply(503);
        // Only the gate's own read is slow; the tab's later reads answer.
        if (urls.filter((u) => u.endsWith("/api/v1/espn/leagues")).length > 1)
          return reply(200, []);
        return new Promise((_, reject) =>
          init.signal?.addEventListener("abort", () => reject(new Error("aborted"))),
        );
      };
      open("lineup", store, fetch);
      // A league this browser chose is read beside the list (#1008): the tab is up at once.
      await vi.advanceTimersByTimeAsync(100);
      expect(screen.queryByText("Reading the league…")).toBeNull();
      expect(urls.some((u) => u.includes("/lineup"))).toBe(true);
      // The gate giving up changes nothing on screen.
      await vi.advanceTimersByTimeAsync(STATE_TIMEOUT_MS + 100);
      expect(screen.queryByText("Reading the league…")).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("a real answer's body", () => {
  // A stand-in answer can be read twice; a real Response cannot, so this finds a second read.
  const real = (status: number, body: unknown) =>
    Promise.resolve(
      new Response(JSON.stringify(body), { status }) as unknown as {
        status: number;
        json(): Promise<unknown>;
      },
    );

  it.each(["lineup", "waivers", "trade"])("is read once on %s", async (tab) => {
    const fetch: LeagueFetch = (url) =>
      url.endsWith("/format")
        ? real(200, { status: "in_season", draftId: "1" })
        : real(409, { detail: "this league's season is over" });
    open(tab, sleeperStore(), fetch);
    await screen.findByText(/This season is over\./);
    expect(screen.queryByText(/isn't ready yet/)).toBeNull();
  });

  it("still says week 1 for the server's before-season words", async () => {
    const fetch: LeagueFetch = (url) =>
      url.endsWith("/format")
        ? real(200, { status: "in_season" })
        : real(409, { detail: "lineup advice is for the regular season" });
    open("lineup", sleeperStore(), fetch);
    await screen.findByText(/starts with week 1/);
  });
});
