import { describe, expect, it } from "vitest";

import { ESPN_CHOICE_KEY, loadChoice, loadPlatform, saveChoice } from "../src/league/load";
import { pageLeague } from "../src/league/page-league";
import { rememberEspn, rememberPlatform, rememberSleeper } from "../src/site/league-link";
import { clearSavedLeague } from "../src/site/saved-league";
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
