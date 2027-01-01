import { beforeEach, describe, expect, it } from "vitest";

import { ESPN_CHOICE_KEY, loadChoice, loadPlatform, saveChoice } from "../src/league/load";
import { pageLeague, tabLeague } from "../src/league/page-league";
import { rememberEspn, rememberPlatform, rememberSleeper } from "../src/site/league-link";
import { loadRemembered, saveRemembered } from "../src/dashboard/remembered";
import { forgetOnDevice } from "../src/site/sign-out";
import { clearSavedLeague, TAB_LEAGUE_KEY } from "../src/site/saved-league";
import { loadSetup, saveSetup } from "../src/site/league-setup";

const A = { leagueId: "1180208371531350016", username: "me", name: "League A" };
const B = { leagueId: "1180208371531350027", username: "me", name: "League B" };
const C = { leagueId: "1180208371531350038", username: "me", name: "League C" };

function browser() {
  const data = new Map<string, string>();
  return {
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => void data.set(key, value),
    removeItem: (key: string) => void data.delete(key),
    keys: () => [...data.keys()],
  };
}

describe("the League page open in two windows", () => {
  it("stays on the league it shows when another is chosen in the other window", () => {
    const store = browser();
    rememberSleeper(store, A);
    const one = pageLeague(store);
    const two = pageLeague(store);
    rememberSleeper(two, B);
    expect(loadChoice(one)).toEqual(A);
    expect(loadChoice(two)).toEqual(B);
    expect(loadChoice(pageLeague(store))).toEqual(B); // the next visit
  });

  it("saves a choice whole: its site too, when the other window left it on another", () => {
    const store = browser();
    rememberSleeper(store, A);
    rememberPlatform(store, "sleeper");
    const one = pageLeague(store);
    const two = pageLeague(store);
    rememberEspn(two, "4242");
    rememberPlatform(two, "espn");
    rememberSleeper(one, C);
    expect(loadPlatform(store)).toBe("sleeper");
    expect(loadChoice(store)).toEqual(C);
    expect(loadSetup(store).source).toMatchObject({ kind: "sleeper", id: C.leagueId });
  });

  it("leaves Your league with the choice that is saved", () => {
    const store = browser();
    rememberSleeper(store, A);
    const one = pageLeague(store);
    rememberSleeper(pageLeague(store), B);
    // Window one reads its league's draft day, which fills in "Your league".
    saveSetup(one, {
      ...loadSetup(one),
      source: { kind: "sleeper", id: A.leagueId },
      settingsRead: true,
    });
    expect(loadSetup(store).source).toMatchObject({ kind: "sleeper", id: B.leagueId });
  });

  it("forgets the league when it is told to", () => {
    const store = browser();
    rememberSleeper(store, A);
    const one = pageLeague(store);
    one.removeItem("ontheclock.league.v1");
    expect(loadChoice(one)).toBeNull();
    expect(loadChoice(store)).toBeNull();
  });

  it("does not save its league over a newer choice when its name is read late", () => {
    const store = browser();
    const { name, ...nameless } = A;
    rememberSleeper(store, nameless);
    const one = pageLeague(store);
    rememberSleeper(pageLeague(store), B);
    saveChoice(one, { ...nameless, name });
    expect(loadChoice(one)).toEqual(A);
    expect(loadChoice(store)).toEqual(B);
  });

  it("saves a name read late while its league is still the saved one", () => {
    const store = browser();
    const { name, ...nameless } = A;
    rememberSleeper(store, nameless);
    saveChoice(pageLeague(store), { ...nameless, name });
    expect(loadChoice(store)).toEqual(A);
  });

  it("never writes back a league forgotten in another window", () => {
    const store = browser();
    rememberSleeper(store, A);
    rememberEspn(store, "4242");
    const one = pageLeague(store);
    clearSavedLeague(store);
    rememberPlatform(one, "espn");
    expect(loadChoice(store)).toBeNull();
    expect(store.getItem(ESPN_CHOICE_KEY)).toBeNull();
    rememberSleeper(one, C);
    expect(loadChoice(store)).toEqual(C);
    expect(store.getItem(ESPN_CHOICE_KEY)).toBeNull();
  });

  it("keeps an ESPN league chosen first in another window", () => {
    const store = browser();
    rememberSleeper(store, A);
    const one = pageLeague(store);
    const two = pageLeague(store);
    rememberEspn(two, "4242");
    rememberPlatform(two, "espn");
    rememberSleeper(one, C);
    expect(store.getItem(ESPN_CHOICE_KEY)).toBe("4242");
  });
});

describe("a reload of the League page with another league chosen in another window", () => {
  beforeEach(() => sessionStorage.clear());

  /** One tab: opens the page, and leaves it as a browser does. */
  const open = (store: ReturnType<typeof browser>, reloaded: boolean) =>
    tabLeague(window, store, () => reloaded);
  const leave = () => window.dispatchEvent(new Event("pagehide"));

  it("comes back to the league that was on screen, and leaves the saved one alone", () => {
    const store = browser();
    rememberSleeper(store, A);
    open(store, false);
    rememberSleeper(store, B);
    rememberEspn(store, "4242");
    rememberPlatform(store, "espn");
    leave();
    const again = open(store, true);
    expect(loadPlatform(again)).toBe("sleeper");
    expect(loadChoice(again)).toEqual(A);
    expect(loadPlatform(store)).toBe("espn");
    expect(loadChoice(store)).toEqual(B);
  });

  it("opens the saved league when it is opened, not reloaded", () => {
    const store = browser();
    rememberSleeper(store, A);
    open(store, false);
    rememberSleeper(store, B);
    leave();
    expect(loadChoice(open(store, false))).toEqual(B);
    expect(sessionStorage.getItem(TAB_LEAGUE_KEY)).toBeNull();
  });

  it("does not bring back a league forgotten in another window", () => {
    const store = browser();
    rememberSleeper(store, A);
    open(store, false);
    clearSavedLeague(store);
    leave();
    expect(loadChoice(open(store, true))).toBeNull();
  });

  it("takes the league chosen elsewhere when this page had none", () => {
    const store = browser();
    open(store, false);
    rememberSleeper(store, A);
    leave();
    expect(loadChoice(open(store, true))).toEqual(A);
  });

  it("keeps no note once the person signs out, and survives a damaged one", () => {
    const store = browser();
    rememberSleeper(store, A);
    sessionStorage.setItem(TAB_LEAGUE_KEY, "{oops");
    expect(loadChoice(open(store, true))).toEqual(A);
    sessionStorage.setItem(TAB_LEAGUE_KEY, "{}");
    clearSavedLeague(store);
    expect(sessionStorage.getItem(TAB_LEAGUE_KEY)).toBeNull();
  });
});

describe("the last person's notes of what was seen, through the League page's store", () => {
  const SEEN = "otc.news-seen.espn.11111111";

  it("go when another key replaces theirs, and when they sign out", () => {
    for (const forget of [
      (page: ReturnType<typeof pageLeague>) =>
        saveRemembered(page, { ...loadRemembered(page), token: "otc_next" }),
      forgetOnDevice,
    ]) {
      const store = browser();
      const page = pageLeague(store);
      saveRemembered(page, { ...loadRemembered(page), token: "otc_first" });
      page.setItem(SEEN, "x");
      forget(page);
      expect(store.getItem(SEEN)).toBeNull();
    }
  });
});
