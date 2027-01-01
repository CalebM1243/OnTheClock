/** Sleeper renews a league under a new number (#1313): this year's is offered, and only
 * a tap switches to it. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { SleeperUserLeague } from "../src/core/api.gen";
import { App } from "../src/dashboard/app";
import { DRAFT_NIGHT_CSS } from "../src/dashboard/draft-night";
import type { TextStore } from "../src/dashboard/remembered";
import { LeagueApp } from "../src/league/LeagueApp";
import { loadChoice, saveChoice, type LeagueFetch } from "../src/league/load";
import { findRenewal, renewalSeason } from "../src/league/renewal";
import { loadSetup } from "../src/site/league-setup";
import { NewSeasonRow } from "../src/site/NewSeasonRow";
import { DEFAULT_SETUP } from "../src/site/league-setup";
import { startOn } from "./more-tabs";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const TOKEN = "league-token-0123456789";
const OLD = "1180208371531350016";
const NEW = "1290208371531350017";

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

function sleeperStore(): Store {
  const store = new Store();
  saveChoice(store, { leagueId: OLD, username: "me", name: "Office" });
  store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
  return store;
}

function league(extra: Partial<SleeperUserLeague> = {}): SleeperUserLeague {
  return {
    leagueId: NEW,
    name: "Office",
    teams: 12,
    guillotine: false,
    formatName: "",
    lastSeason: false,
    status: "pre_draft",
    draftId: "77",
    draftStart: null,
    season: "2028",
    previousLeagueId: OLD,
    ...extra,
  };
}

const reply = (status: number, body: unknown) =>
  Promise.resolve({ status, json: () => Promise.resolve(body) });

/** A server with last year's league over, and `list` as this season's leagues. */
function server(list: readonly SleeperUserLeague[] | null, status = "complete") {
  const urls: string[] = [];
  const fetch: LeagueFetch = (url) => {
    urls.push(url);
    if (url.includes("/users/me/leagues")) return list === null ? reply(503, {}) : reply(200, list);
    if (url.includes(`/${NEW}/format`)) return reply(200, { status: "pre_draft", name: "Office" });
    if (url.includes("/format")) return reply(200, { status, name: "Office", teams: 12 });
    return reply(409, { detail: "This league's season ended after week 17." });
  };
  return { fetch, urls, lists: () => urls.filter((u) => u.includes("/users/")).length };
}

function openLeague(store: Store, fetch: LeagueFetch) {
  render(
    <LeagueApp
      serverUrl="https://x.test"
      storage={store}
      fetch={fetch}
      now={() => 0}
      tabHistory={startOn("week")}
    />,
  );
}

describe("finding this year's league", () => {
  const old = { leagueId: OLD, name: "Office", teams: 12 };

  it("goes by the number it was renewed from", () => {
    expect(findRenewal([league({ name: "Renamed" })], old)).toMatchObject({ sure: true });
  });

  it("offers the one that fits by name and size after two renewals", () => {
    const twice = league({ previousLeagueId: "1" });
    expect(findRenewal([twice], old)).toMatchObject({ kind: "found", sure: false });
    expect(findRenewal([twice, league({ leagueId: "2", previousLeagueId: "3" })], old)).toEqual({
      kind: "look",
    });
    expect(findRenewal([league({ previousLeagueId: "1", teams: 10 })], old)).toBeNull();
    expect(findRenewal([league({ previousLeagueId: null })], old)).toBeNull();
  });

  it("offers nothing while the old league is still this season's", () => {
    const listed = league({ leagueId: OLD, previousLeagueId: "1" });
    expect(findRenewal([listed, league({ previousLeagueId: "9" })], old)).toBeNull();
  });

  it("asks only from January to August", () => {
    expect(renewalSeason(new Date(2028, 1, 20).getTime())).toBe(true);
    expect(renewalSeason(new Date(2028, 9, 1).getTime())).toBe(false);
  });
});

describe("the League page when last year's is over", () => {
  it("offers this year's league and switches only on a tap", async () => {
    const store = sleeperStore();
    openLeague(store, server([league()]).fetch);
    await screen.findByText("This season is over");
    const go = await screen.findByRole("button", { name: "Go to this year's league" });
    expect(loadChoice(store)?.leagueId).toBe(OLD);
    fireEvent.click(go);
    await waitFor(() => expect(loadChoice(store)?.leagueId).toBe(NEW));
    await waitFor(() => expect(loadSetup(store).source).toMatchObject({ id: NEW }));
    await screen.findByText("Not drafted yet");
  });

  it.each([
    ["no renewed league", []],
    ["a failed read", null],
  ])("offers nothing with %s", async (_, list) => {
    const api = server(list);
    openLeague(sleeperStore(), api.fetch);
    await screen.findByText("This season is over");
    await waitFor(() => expect(api.lists()).toBe(1));
    expect(screen.queryByRole("button", { name: /this year|this league/i })).toBeNull();
  });

  it("asks nothing while the league is in play", async () => {
    const api = server([league()], "in_season");
    openLeague(sleeperStore(), api.fetch);
    await waitFor(() => expect(api.urls.length).toBeGreaterThan(1));
    expect(api.lists()).toBe(0);
  });
});

describe("the Draft page and the Prep pages", () => {
  const over = { state: { kind: "over" }, name: "Office", draftSlot: null } as const;

  it("offers it on the Draft page, with the recap as the plain button", async () => {
    const renewed = vi.fn();
    const store = sleeperStore();
    render(
      <App
        serverUrl="https://x.test"
        storage={store}
        leagueId={OLD}
        leagueUser="me"
        readLeague={() => Promise.resolve(over)}
        loadLeagues={() =>
          Promise.resolve({ kind: "ok", leagues: [league({ status: "in_season" })] })
        }
      />,
    );
    await screen.findByRole("button", { name: "Go to this year's league" });
    const recap = screen.getByRole("link", { name: "See the season recap" });
    expect(recap.getAttribute("data-kind")).toBeNull();
    expect(renewed).not.toHaveBeenCalled();
  });

  it("offers it in the Prep pages' league row, between seasons only", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2028, 2, 1));
    const row = (fetch: LeagueFetch) => (
      <NewSeasonRow
        setup={{ ...DEFAULT_SETUP, source: { kind: "sleeper", id: OLD } }}
        storage={sleeperStore()}
        serverUrl="https://x.test"
        token={TOKEN}
        fetch={fetch}
      />
    );
    render(row(server([league()]).fetch));
    await screen.findByRole("button", { name: "Go to this year's league" });
    cleanup();
    vi.setSystemTime(new Date(2028, 10, 1));
    const api = server([league()]);
    render(row(api.fetch));
    await new Promise((r) => setTimeout(r, 20));
    expect(api.urls).toEqual([]);
  });
});

describe("the offer on the Draft page at large text", () => {
  it("lets its words take two lines, inside the card", () => {
    // Buttons keep to one line by default; at double-size text on a phone this one is
    // wider than the card it stands in.
    expect(DRAFT_NIGHT_CSS).toMatch(
      /\.ots-new-season-line \.ot-btn \{[^}]*white-space: normal;[^}]*\}/,
    );
  });
});
