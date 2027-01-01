import { describe, expect, it } from "vitest";

import { loadChoice, loadPlatform, saveChoice } from "../src/league/load";
import { keepCarry, takeCarry } from "../src/league/iphone-carry";
import { CARRY_COOKIE } from "../src/site/carry-cookie";
import { clearSavedLeague } from "../src/site/saved-league";

/** A cookie jar that behaves as `document.cookie` does for one cookie at a time. */
function jar(start: Record<string, string> = {}) {
  const held = new Map(Object.entries(start));
  const written: string[] = [];
  return {
    written,
    held,
    get cookie(): string {
      return [...held].map(([name, value]) => `${name}=${value}`).join("; ");
    },
    set cookie(line: string) {
      written.push(line);
      const [pair = "", ...attributes] = line.split(";").map((part) => part.trim());
      const at = pair.indexOf("=");
      const name = pair.slice(0, at);
      if (attributes.includes("Max-Age=0")) held.delete(name);
      else held.set(name, pair.slice(at + 1));
    },
  };
}

function storage(start: Record<string, string> = {}) {
  const held = new Map(Object.entries(start));
  return {
    getItem: (key: string) => held.get(key) ?? null,
    setItem: (key: string, value: string) => void held.set(key, value),
    removeItem: (key: string) => void held.delete(key),
  };
}

const LEAGUE = "1179000000000000001";
const sleeper = encodeURIComponent(`lineup/sleeper/${LEAGUE}/Some_Manager`);

describe("keeping the league for the home-screen app", () => {
  it("writes one cookie for the League page only, for a day", () => {
    const cookies = jar();
    keepCarry(cookies, "sleeper", LEAGUE, "Some_Manager");
    expect(cookies.written).toEqual([
      `${CARRY_COOKIE}=${sleeper}; Path=/app/league/; Secure; SameSite=Strict; Max-Age=86400`,
    ]);
  });

  it("writes an ESPN league without a username", () => {
    const cookies = jar();
    keepCarry(cookies, "espn", "24681357", "Some_Manager");
    expect(cookies.held.get(CARRY_COOKIE)).toBe(encodeURIComponent("lineup/espn/24681357"));
  });

  it.each([
    ["sleeper", LEAGUE, null],
    ["sleeper", LEAGUE, "<script>"],
    ["sleeper", "12; Path=/", "me"],
    ["sleeper", LEAGUE, "a".repeat(200)],
    ["espn", "abc", null],
  ] as const)("writes nothing for %s %s %s", (platform, league, username) => {
    const cookies = jar();
    keepCarry(cookies, platform, league, username);
    expect(cookies.written).toEqual([]);
  });
});

describe("the first opening from the home screen", () => {
  it("saves a Sleeper league as the choice and deletes the cookie", () => {
    const cookies = jar({ [CARRY_COOKIE]: sleeper });
    const store = storage();
    takeCarry(cookies, store, true);
    expect(loadChoice(store)).toEqual({ leagueId: LEAGUE, username: "Some_Manager" });
    expect(loadPlatform(store)).toBe("sleeper");
    expect(cookies.held.size).toBe(0);
    expect(cookies.written.at(-1)).toContain("Path=/app/league/");
  });

  it("saves an ESPN league", () => {
    const cookies = jar({ [CARRY_COOKIE]: encodeURIComponent("lineup/espn/24681357") });
    const store = storage();
    takeCarry(cookies, store, true);
    expect(loadPlatform(store)).toBe("espn");
    expect(store.getItem("ontheclock.league.espn.v1")).toBe("24681357");
  });

  it("is left alone in a normal browser tab", () => {
    const cookies = jar({ [CARRY_COOKIE]: sleeper });
    const store = storage();
    takeCarry(cookies, store, false);
    takeCarry(cookies, store, undefined);
    expect(loadChoice(store)).toBeNull();
    expect(cookies.written).toEqual([]);
  });

  it("never replaces a league that is already saved", () => {
    const cookies = jar({ [CARRY_COOKIE]: sleeper });
    const store = storage();
    saveChoice(store, { leagueId: "1179000000000000002", username: "other" });
    takeCarry(cookies, store, true);
    expect(loadChoice(store)?.leagueId).toBe("1179000000000000002");
  });

  it.each([
    "<script>",
    "a".repeat(200),
    "%E0%A4%A",
    encodeURIComponent(`waivers/sleeper/${LEAGUE}/me`),
    encodeURIComponent(`rivalries/sleeper/${LEAGUE}/me`),
    encodeURIComponent(`lineup/sleeper/${LEAGUE}`),
    encodeURIComponent("lineup/espn"),
    encodeURIComponent("lineup"),
    encodeURIComponent(`lineup/sleeper/${LEAGUE}/me/more`),
  ])("drops and deletes the bad value %s", (value) => {
    const cookies = jar({ [CARRY_COOKIE]: value });
    const store = storage();
    takeCarry(cookies, store, true);
    expect(loadChoice(store)).toBeNull();
    expect(store.getItem("ontheclock.league.platform.v1")).toBeNull();
    expect(cookies.held.size).toBe(0);
  });

  it("goes when the person signs out or the account is deleted", () => {
    const cookies = jar({ [CARRY_COOKIE]: sleeper });
    clearSavedLeague(storage(), cookies);
    expect(cookies.held.size).toBe(0);
  });
});
