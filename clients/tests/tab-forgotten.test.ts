import { beforeEach, describe, expect, it, vi } from "vitest";

import type { TextStore } from "../src/dashboard/remembered";
import { PLATFORM_KEY, SLEEPER_CHOICE_KEY } from "../src/league/load";
import { tabLeague } from "../src/league/page-league";
import { watchLeaving } from "../src/site/left-elsewhere";
import { clearSavedLeague, FORGOTTEN_KEY, TAB_LEAGUE_KEY } from "../src/site/saved-league";
import { SIGNED_IN_NOTE } from "../src/site/signed-in-note";

const FIRST = JSON.stringify({ leagueId: "111", username: "first" });
const SECOND = JSON.stringify({ leagueId: "222", username: "second" });
const store: TextStore & { removeItem(key: string): void } = localStorage;

function choose(league: string): void {
  store.setItem(PLATFORM_KEY, "sleeper");
  store.setItem(SLEEPER_CHOICE_KEY, league);
  store.setItem(SIGNED_IN_NOTE, "1");
}
const leave = (): boolean => window.dispatchEvent(new Event("pagehide"));

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
});

describe("a League page left after someone signed out", () => {
  it("notes no league", () => {
    choose(FIRST);
    tabLeague(window, store, () => false);
    clearSavedLeague(store);
    leave();
    expect(sessionStorage.getItem(TAB_LEAGUE_KEY)).toBeNull();
  });

  it("comes back with the league of whoever is here now", () => {
    choose(FIRST);
    tabLeague(window, store, () => false);
    clearSavedLeague(store);
    choose(SECOND);
    leave();
    expect(tabLeague(window, store, () => true).getItem(SLEEPER_CHOICE_KEY)).toBe(SECOND);
  });
});

describe("a window that slept through a sign-out", () => {
  it("is loaded again when someone else has signed in since", () => {
    choose(FIRST);
    const reload = vi.fn();
    const stop = watchLeaving(window, store, reload);
    clearSavedLeague(store);
    choose(SECOND);
    const [key, newValue] = [FORGOTTEN_KEY, store.getItem(FORGOTTEN_KEY)];
    window.dispatchEvent(new StorageEvent("storage", { key, oldValue: null, newValue }));
    expect(reload).toHaveBeenCalledTimes(1);
    stop();
  });
});
