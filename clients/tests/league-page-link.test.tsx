/** The League page and "Your league" pass a choice on when it is made, never on opening. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { TextStore } from "../src/dashboard/remembered";
import { LeagueApp } from "../src/league/LeagueApp";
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
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

const A = "1180000000000000001";
const B = "1180000000000000002";
const fetch: LeagueFetch = () => Promise.resolve({ status: 200, json: () => Promise.resolve([]) });

function open(store: Store, links?: (cb: (hash: string) => void) => () => void) {
  render(
    <LeagueApp
      serverUrl="https://x.test"
      storage={store}
      fetch={fetch}
      now={() => 0}
      {...(links === undefined ? {} : { links })}
    />,
  );
}

describe("the League page and Your league", () => {
  it("does not pull the League page back to the record's league when it opens", () => {
    const store = new Store();
    saveSetup(store, { ...DEFAULT_SETUP, source: { kind: "sleeper", id: A } });
    saveChoice(store, { leagueId: B, username: "me", name: "Newer" });
    open(store);
    expect(screen.getByText("Newer")).toBeTruthy();
    expect(loadChoice(store)?.leagueId).toBe(B);
    expect(loadSetup(store).source).toEqual({ kind: "sleeper", id: A });
  });

  it("writes a tapped alert's league into the record, and stays there on the next open", async () => {
    const store = new Store();
    saveSetup(store, { ...DEFAULT_SETUP, source: { kind: "sleeper", id: A } });
    saveChoice(store, { leagueId: A, username: "me" });
    let tap: (hash: string) => void = () => undefined;
    open(store, (cb) => {
      tap = cb;
      return () => undefined;
    });
    tap(`#waivers/sleeper/${B}/me`);
    expect(loadChoice(store)?.leagueId).toBe(B);
    // "Your league" hears of it once it has answered.
    await waitFor(() =>
      expect(loadSetup(store)).toMatchObject({
        source: { kind: "sleeper", id: B },
        settingsRead: false,
      }),
    );
    cleanup();
    open(store);
    expect(loadChoice(store)?.leagueId).toBe(B);
  });

  it("keeps ESPN picked without a league tapped, across opens", () => {
    const store = new Store();
    saveSetup(store, { ...DEFAULT_SETUP, source: { kind: "sleeper", id: A } });
    saveChoice(store, { leagueId: A, username: "me" });
    open(store);
    fireEvent.click(screen.getByRole("button", { name: "Switch league" }));
    fireEvent.click(screen.getByRole("button", { name: /^ESPN/ }));
    expect(loadPlatform(store)).toBe("espn");
    cleanup();
    open(store);
    expect(loadPlatform(store)).toBe("espn");
    expect(store.getItem(ESPN_CHOICE_KEY)).toBeNull();
  });

  it("keeps a platform saved before this update", async () => {
    const store = new Store();
    savePlatform(store, "espn");
    store.setItem(ESPN_CHOICE_KEY, "123456");
    open(store);
    await waitFor(() => expect(loadPlatform(store)).toBe("espn"));
    expect(loadSetup(store).source).toEqual({ kind: "typed" });
  });
});
