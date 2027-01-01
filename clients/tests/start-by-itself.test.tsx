/** A new person's start page does the rest by itself: the Sleeper league the front page has
 * just shown opens after signing in, and an ESPN league opens once the extension has read it. */
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { TextStore } from "../src/dashboard/remembered";
import { LeagueApp } from "../src/league/LeagueApp";
import { loadChoice, TYPED_USER_KEY, type LeagueFetch } from "../src/league/load";
import { LOOK_BY_ITSELF_FOR_MS, LOOK_BY_ITSELF_MS } from "../src/league/to-computer";
import { forgetAccountProbe } from "../src/site/account-probe";
import { FRONT_PEEK_KEY } from "../src/site/saved-league";
import { backable } from "./more-tabs";

const LEAGUE = "1180208371531350016";
const ESPN = "22222201";

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

/** What the server says; a test changes it as it goes. */
const said = { signedIn: true, extension: false, espn: [] as unknown[], espnStatus: 200 };

beforeEach(() => {
  Object.assign(said, { signedIn: true, extension: false, espn: [], espnStatus: 200 });
  forgetAccountProbe();
  vi.stubGlobal("fetch", () =>
    Promise.resolve({ ok: true, json: () => Promise.resolve({ ...said, google: true }) }),
  );
});

afterEach(() => {
  cleanup();
  forgetAccountProbe();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

function open(store: Store) {
  const urls: string[] = [];
  const fetch: LeagueFetch = (url) => {
    urls.push(url);
    const reply = (status: number, body: unknown) =>
      Promise.resolve({ status, json: () => Promise.resolve(body) });
    if (url.includes("/users/"))
      return reply(200, [{ leagueId: LEAGUE, name: "Office", teams: 12, guillotine: false }]);
    if (url.endsWith("/espn/leagues")) return reply(said.espnStatus, said.espn);
    if (url.endsWith("/espn-leagues")) return reply(200, []);
    return reply(404, {});
  };
  render(
    <LeagueApp
      serverUrl=""
      storage={store}
      fetch={fetch}
      now={() => Date.now()}
      tabHistory={backable()}
    />,
  );
  return { searches: () => urls.filter((url) => url.includes("/users/")), urls };
}

describe("a name the front page has shown the league of", () => {
  it("is looked up without a press, and the only league opens", async () => {
    const store = new Store();
    store.setItem(FRONT_PEEK_KEY, "casey");
    const { searches } = open(store);
    await waitFor(() =>
      expect(loadChoice(store)).toMatchObject({ leagueId: LEAGUE, username: "casey" }),
    );
    expect(searches()).toHaveLength(1);
  });

  it("wins over an ESPN league the server already has", async () => {
    said.espn = [{ leagueId: ESPN, season: 2026, readAt: new Date().toISOString() }];
    const store = new Store();
    store.setItem(FRONT_PEEK_KEY, "casey");
    open(store);
    await waitFor(() => expect(loadChoice(store)?.leagueId).toBe(LEAGUE));
  });

  it("waits for the button signed out, and for a name typed here since", async () => {
    const store = new Store();
    store.setItem(FRONT_PEEK_KEY, "casey");
    store.setItem(TYPED_USER_KEY, "someone_else");
    const { searches } = open(store);
    await screen.findByDisplayValue("someone_else");
    await act(() => new Promise((done) => setTimeout(done, 20)));
    expect(searches()).toEqual([]);
    cleanup();
    forgetAccountProbe();
    said.signedIn = false;
    const stranger = new Store();
    stranger.setItem(FRONT_PEEK_KEY, "casey");
    const out = open(stranger);
    await act(() => new Promise((done) => setTimeout(done, 20)));
    expect(out.searches()).toEqual([]);
  });
});

describe("the ESPN steps", () => {
  const start = async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const store = new Store();
    const { urls } = open(store);
    fireEvent.click(await screen.findByRole("button", { name: /^ESPN/ }));
    await screen.findByText("Sign in to it");
    return { store, looks: () => urls.filter((url) => url.endsWith("/espn/leagues")).length };
  };
  const wait = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));

  it("give way to the league once it has been read, with nothing pressed", async () => {
    await start();
    said.espn = [{ leagueId: ESPN, season: 2026, readAt: new Date().toISOString() }];
    await wait(LOOK_BY_ITSELF_MS + 50);
    await waitFor(() => expect(screen.queryByText("Find your team")).toBeNull());
  });

  it("shrink to the last one when the extension has signed in, with a way to ESPN", async () => {
    await start();
    expect(screen.getByRole("link", { name: "Go to ESPN" }).getAttribute("data-kind")).toBeNull();
    said.extension = true;
    await wait(LOOK_BY_ITSELF_MS + 50);
    await waitFor(() => expect(screen.queryByText("Sign in to it")).toBeNull());
    const go = screen.getByRole("link", { name: "Go to ESPN" });
    expect(go.getAttribute("href")).toBe("https://fantasy.espn.com/football/");
    expect(go.getAttribute("data-kind")).toBe("primary");
  });

  it("stay when a look of its own fails, and say so when the person looks", async () => {
    await start();
    said.espnStatus = 503;
    await wait(LOOK_BY_ITSELF_MS + 50);
    expect(screen.getByText("Sign in to it")).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Look again" }));
    expect(await screen.findByRole("alert")).toBeTruthy();
  });

  it("stop looking after ten minutes", async () => {
    const { looks } = await start();
    const rounds = LOOK_BY_ITSELF_FOR_MS / LOOK_BY_ITSELF_MS;
    for (let i = 0; i <= rounds; i++) await wait(LOOK_BY_ITSELF_MS);
    const then = looks();
    expect(then).toBeGreaterThan(50);
    for (let i = 0; i < 5; i++) await wait(LOOK_BY_ITSELF_MS);
    expect(looks()).toBe(then);
  });
});
