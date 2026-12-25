import { describe, expect, it } from "vitest";

import { loadChoice, loadPlatform } from "../src/league/load";
import { pageLeague } from "../src/league/page-league";
import { rememberEspn, rememberPlatform, rememberSleeper } from "../src/site/league-link";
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
});
