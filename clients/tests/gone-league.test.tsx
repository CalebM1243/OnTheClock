/** A link or a saved league that isn't there any more (issue #1549). */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { TextStore } from "../src/dashboard/remembered";
import { LeagueApp } from "../src/league/LeagueApp";
import { followLink, linkAnswered, neverAnswered, undoLink } from "../src/league/linked";
import { parseDeepLink } from "../src/league/deep-link";
import {
  ESPN_CHOICE_KEY,
  loadChoice,
  loadPlatform,
  saveChoice,
  savePlatform,
  type LeagueFetch,
} from "../src/league/load";
import { DEFAULT_SETUP, loadSetup, saveSetup } from "../src/site/league-setup";

afterEach(cleanup);

class Store implements TextStore {
  readonly data = new Map<string, string>([
    ["ontheclock.dashboard.v1", JSON.stringify({ token: "k".repeat(24) })],
  ]);
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
  removeItem(key: string): void {
    this.data.delete(key);
  }
}

const MINE = "1180000000000000001";
const GONE = "1180000000000000009";
const BLOCK = "This league isn't here any more";

/** Every league but the gone one answers; `status` overrides for the gone one. */
function server(extra: (url: string) => [number, unknown] | null = () => null) {
  const fetch: LeagueFetch = (url) => {
    const [status, body] = extra(url) ?? (url.includes(GONE) ? [404, {}] : [200, []]);
    return Promise.resolve({ status, json: () => Promise.resolve(body) });
  };
  return fetch;
}

function working(): Store {
  const store = new Store();
  savePlatform(store, "sleeper");
  saveChoice(store, { leagueId: MINE, username: "me", name: "Sunday Crew" });
  saveSetup(store, { ...DEFAULT_SETUP, source: { kind: "sleeper", id: MINE } });
  return store;
}

function open(store: Store, hash = "", fetch = server()) {
  render(
    <LeagueApp
      serverUrl="https://x.test"
      storage={store}
      fetch={fetch}
      now={() => 0}
      startHash={hash}
    />,
  );
}

describe("a link to a league that is gone", () => {
  it("says so, keeps the working league saved and leads back to it", async () => {
    const store = working();
    open(store, `#lineup/sleeper/${GONE}/me`);
    await waitFor(() => screen.getByText(BLOCK));
    expect(loadChoice(store)?.leagueId).toBe(MINE);
    expect(loadSetup(store).source).toEqual({ kind: "sleeper", id: MINE });
    fireEvent.click(screen.getByRole("button", { name: "Back to Sunday Crew" }));
    await waitFor(() => expect(screen.queryByText(BLOCK)).toBeNull());
    expect(loadChoice(store)?.leagueId).toBe(MINE);
  });

  it("offers a try again that can work: a hiccup", async () => {
    const store = working();
    let down = true;
    open(
      store,
      `#lineup/sleeper/${GONE}/me`,
      server((url) => (url.includes(GONE) && !down ? [200, []] : null)),
    );
    await waitFor(() => screen.getByText(BLOCK));
    down = false;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(screen.queryByText(BLOCK)).toBeNull());
    await waitFor(() => expect(loadSetup(store).source).toEqual({ kind: "sleeper", id: GONE }));
    expect(loadChoice(store)?.leagueId).toBe(GONE);
  });

  it("says nothing of the league when the whole server is switched off", async () => {
    const store = working();
    const off = { status: "error", code: 404, message: "Application not found" };
    open(
      store,
      "",
      server(() => [404, off]),
    );
    await new Promise((r) => setTimeout(r, 60));
    expect(screen.queryByText(BLOCK)).toBeNull();
    expect(loadChoice(store)?.leagueId).toBe(MINE);
  });

  it("switches to a league of one's own and stays there", async () => {
    const store = working();
    const other = "1180000000000000002";
    open(store, `#lineup/sleeper/${other}/me`);
    await waitFor(() => expect(loadSetup(store).source).toEqual({ kind: "sleeper", id: other }));
    expect(loadChoice(store)?.leagueId).toBe(other);
  });

  it("offers the chooser when there was no league before", async () => {
    const store = new Store();
    open(store, `#lineup/sleeper/${GONE}/me`);
    await waitFor(() => screen.getByText(BLOCK));
    fireEvent.click(screen.getByRole("button", { name: "Choose a league" }));
    await waitFor(() => expect(screen.queryByText(BLOCK)).toBeNull());
    expect(loadChoice(store)).toBeNull();
  });

  it("says the same of a saved league that was deleted, and forgets it only on a tap", async () => {
    const store = new Store();
    saveChoice(store, { leagueId: GONE, username: "me" });
    open(store);
    await waitFor(() => screen.getByText(BLOCK));
    expect(loadChoice(store)?.leagueId).toBe(GONE);
    fireEvent.click(screen.getByRole("button", { name: "Choose a league" }));
    await waitFor(() => expect(loadChoice(store)).toBeNull());
  });

  it("says how to read an unknown ESPN league, when there is another to go back to", async () => {
    const store = working();
    open(
      store,
      "#lineup/espn/999",
      server((url) => (url.includes("999") ? [404, {}] : null)),
    );
    await waitFor(() => screen.getByText(/Open it on ESPN once/));
    expect(screen.getByRole("heading", { name: "We haven't read this league yet" })).toBeTruthy();
    expect(screen.queryByText(/deleted/)).toBeNull(); // we only know that we have no read of it
    expect(loadPlatform(store)).toBe("sleeper");
  });

  it("keeps the ESPN page's own words when there is no other league", async () => {
    const store = new Store();
    open(
      store,
      "#lineup/espn/999",
      server((url) => (url.includes("999") ? [404, {}] : null)),
    );
    await new Promise((r) => setTimeout(r, 60));
    expect(screen.queryByText(BLOCK)).toBeNull();
    expect(store.getItem(ESPN_CHOICE_KEY)).toBe("999");
  });
});

describe("a linked league before it has answered", () => {
  const link = parseDeepLink(`#lineup/sleeper/${GONE}/me`)!;

  it("has no card of its own, and is taken back whole", () => {
    const store = working();
    followLink(store, link);
    followLink(store, link); // a second tap keeps the first "before"
    expect(neverAnswered(store, "sleeper", GONE)).toBe(true);
    followLink(store, parseDeepLink(`#lineup/sleeper/${GONE}`)!); // names no league
    expect(loadSetup(store).source).toEqual({ kind: "sleeper", id: MINE });
    expect(undoLink(store, "sleeper", GONE)?.back?.leagueId).toBe(MINE);
    expect(neverAnswered(store, "sleeper", GONE)).toBe(false);
  });

  it("opens the page all the same when this browser can keep nothing more", () => {
    const store = working();
    store.setItem = () => {
      throw new Error("QuotaExceededError");
    };
    expect(() => followLink(store, link)).not.toThrow();
    expect(() => undoLink(store, "sleeper", GONE)).not.toThrow();
    expect(loadChoice(store)?.leagueId).toBe(MINE);
  });

  it("is the person's own once it answered", () => {
    const store = working();
    followLink(store, link);
    linkAnswered(store, "sleeper", GONE);
    expect(undoLink(store, "sleeper", GONE)).toBeNull();
    expect(loadSetup(store).source).toEqual({ kind: "sleeper", id: GONE });
  });
});
