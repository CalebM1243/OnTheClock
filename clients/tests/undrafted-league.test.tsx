/** A league that hasn't drafted (issue #954): Lineup, Waivers and Trades lead to its draft
 * (or say the season is over, or that it starts with week 1) instead of an error. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { espnState, readState } from "../src/league/draft-state";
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
    return reply(rest, {});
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

  it("gates the three tabs", () => {
    expect([...DRAFT_GATED].sort()).toEqual(["lineup", "trade", "waivers"]);
  });
});

describe.each([
  ["lineup", /Your draft hasn't happened yet/],
  ["waivers", /Your draft hasn't happened yet/],
  ["trade", /Your draft hasn't happened yet/],
])("the %s tab of a league that hasn't drafted", (tab, title) => {
  it("leads to the draft and to practice, with no error and nothing asked of the tab", async () => {
    const { urls, fetch } = server({ status: "pre_draft", draftId: "9001", hasPlayers: false });
    open(tab, sleeperStore(), fetch);
    await screen.findByText(title);
    const follow = screen.getByRole("link", { name: "Follow this league's draft" });
    expect(follow.getAttribute("href")).toBe("/app/?draft=9001");
    const practice = screen.getByRole("link", { name: "Practice in this league" });
    expect(practice.getAttribute("href")).toBe(`/app/practice/?league=${LEAGUE}`);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
    expect(asked(urls, "lineup") || asked(urls, "waivers") || asked(urls, "trade")).toBe(false);
  });

  it("says the draft is on while it is, with the follow link only", async () => {
    const { fetch } = server({ status: "drafting", draftId: "9002" });
    open(tab, sleeperStore(), fetch);
    await screen.findByText("Your draft is on now");
    expect(screen.getByRole("link", { name: "Follow this league's draft" })).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Practice in this league" })).toBeNull();
  });

  it("leaves the follow link out when Sleeper names no draft", async () => {
    const { fetch } = server({ status: "pre_draft", draftId: null });
    open(tab, sleeperStore(), fetch);
    await screen.findByText(title);
    expect(screen.queryByRole("link", { name: "Follow this league's draft" })).toBeNull();
    expect(screen.getByRole("link", { name: "Practice in this league" })).toBeTruthy();
  });

  it("says the season is over, with no error", async () => {
    const { urls, fetch } = server({ status: "complete", draftId: "9003" });
    open(tab, sleeperStore(), fetch);
    await screen.findByText("This season is over");
    expect(screen.getByRole("button", { name: "See the season recap" })).toBeTruthy();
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
  const kept = (drafted: boolean | null) => ({
    leagueId: "4455",
    name: "ESPN league",
    season: 2026,
    readAt: "2026-08-01T00:00:00Z",
    teams: 10,
    slots: {},
    guillotine: false,
    seasonOver: false,
    drafted,
  });
  const espnServer = (drafted: boolean | null) => {
    const urls: string[] = [];
    const fetch: LeagueFetch = (url) => {
      urls.push(url);
      return url.endsWith("/api/v1/espn/leagues") ? reply(200, [kept(drafted)]) : reply(409);
    };
    return { urls, fetch };
  };

  it("gets the card without a follow link, and no extension complaint", async () => {
    const { fetch } = espnServer(false);
    open("lineup", espnStore(), fetch);
    await screen.findByText("Your draft hasn't happened yet");
    expect(
      screen.getByText(/Open the draft room on your computer with the extension on/),
    ).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Follow this league's draft" })).toBeNull();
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
    open("lineup", sleeperStore(), fetch);
    fireEvent.click(await screen.findByRole("button", { name: "See the season recap" }));
    await waitFor(() => expect(screen.queryByText("This season is over")).toBeNull());
  });
});
