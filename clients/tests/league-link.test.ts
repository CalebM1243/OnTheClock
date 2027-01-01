/** The League page's own choice and "Your league" name the same league. */
import { describe, expect, it } from "vitest";

import {
  ESPN_CHOICE_KEY,
  loadChoice,
  loadPlatform,
  loadYahooChoice,
  saveChoice,
  savePlatform,
} from "../src/league/load";
import {
  SLEEPER_USER_KEY,
  sendLeagueToLeaguePage,
  leagueOnLeaguePage,
  loadSetupWithLeague,
  rememberEspn,
  rememberPlatform,
  rememberSleeper,
  rememberYahoo,
  writeLeagueToSetup,
} from "../src/site/league-link";
import { DEFAULT_SETUP, describeSetup, loadSetup, saveSetup } from "../src/site/league-setup";

class Memory {
  data: Record<string, string> = {};
  getItem(key: string): string | null {
    return this.data[key] ?? null;
  }
  setItem(key: string, value: string): void {
    this.data[key] = value;
  }
}

const SLEEPER = "1180208371531350016";

describe("the League page's league", () => {
  it("is none until one is chosen", () => {
    expect(leagueOnLeaguePage(new Memory())).toEqual({ kind: "typed" });
  });

  it("is the Sleeper league or the ESPN league of the platform in use", () => {
    const s = new Memory();
    saveChoice(s, { leagueId: SLEEPER, username: "me" });
    expect(leagueOnLeaguePage(s)).toEqual({ kind: "sleeper", id: SLEEPER });
    savePlatform(s, "espn");
    expect(leagueOnLeaguePage(s)).toEqual({ kind: "typed" });
    s.setItem(ESPN_CHOICE_KEY, "123456");
    expect(leagueOnLeaguePage(s)).toEqual({ kind: "espn", id: "123456" });
    s.setItem(ESPN_CHOICE_KEY, "not-a-number");
    expect(leagueOnLeaguePage(s)).toEqual({ kind: "typed" });
  });
});

describe("writing a choice into Your league", () => {
  it("names the league, keeps the rest, and says the settings were not read", () => {
    const s = new Memory();
    saveSetup(s, { ...DEFAULT_SETUP, teams: 8 });
    saveChoice(s, { leagueId: SLEEPER, username: "me" });
    writeLeagueToSetup(s);
    const got = loadSetup(s);
    expect(got).toMatchObject({ teams: 8, source: { kind: "sleeper", id: SLEEPER } });
    expect(got.settingsRead).toBe(false);
    expect(describeSetup(got)).toBe("8 teams · settings: check these · 1 QB · snake");
  });

  it("changes nothing for the league the record already names", () => {
    const s = new Memory();
    saveSetup(s, { ...DEFAULT_SETUP, source: { kind: "sleeper", id: SLEEPER } });
    saveChoice(s, { leagueId: SLEEPER, username: "me" });
    writeLeagueToSetup(s);
    expect(loadSetup(s).settingsRead).toBe(true);
  });

  it("leaves the record's league alone when a platform is picked with no league chosen", () => {
    const s = new Memory();
    saveSetup(s, { ...DEFAULT_SETUP, source: { kind: "sleeper", id: SLEEPER } });
    rememberPlatform(s, "espn");
    expect(loadSetup(s)).toMatchObject({ source: { kind: "sleeper", id: SLEEPER } });
    expect(loadSetup(s).settingsRead).toBe(true);
  });

  it("writes nothing when no league is chosen", () => {
    const s = new Memory();
    writeLeagueToSetup(s);
    expect(s.data).toEqual({});
  });

  it("is quiet when storage is blocked", () => {
    const blocked = {
      getItem: () => {
        throw new Error("blocked");
      },
      setItem: () => {
        throw new Error("blocked");
      },
    };
    expect(() => writeLeagueToSetup(blocked)).not.toThrow();
    expect(() => sendLeagueToLeaguePage(blocked)).not.toThrow();
  });

  it("stands in for a record that names no league, for that visit only", () => {
    const s = new Memory();
    saveChoice(s, { leagueId: SLEEPER, username: "me" });
    const got = loadSetupWithLeague(s);
    expect(got.source).toEqual({ kind: "sleeper", id: SLEEPER });
    expect(got.settingsRead).toBe(false);
    expect(loadSetup(s).source).toEqual({ kind: "typed" });
    // A record that names a league is left as it is.
    saveSetup(s, { ...DEFAULT_SETUP, source: { kind: "sleeper", id: "1180000000000000002" } });
    expect(loadSetupWithLeague(s).source).toEqual({ kind: "sleeper", id: "1180000000000000002" });
  });
});

describe("a league filled in on a prep page", () => {
  it("becomes the ESPN league on the League page", () => {
    const s = new Memory();
    saveSetup(s, { ...DEFAULT_SETUP, source: { kind: "espn", id: "123456" } });
    sendLeagueToLeaguePage(s);
    expect(loadPlatform(s)).toBe("espn");
    expect(s.getItem(ESPN_CHOICE_KEY)).toBe("123456");
  });

  it("becomes the Sleeper league there, with the username already known", () => {
    const s = new Memory();
    s.setItem(SLEEPER_USER_KEY, " me ");
    saveSetup(s, { ...DEFAULT_SETUP, source: { kind: "sleeper", id: SLEEPER } });
    sendLeagueToLeaguePage(s);
    expect(loadChoice(s)).toEqual({ leagueId: SLEEPER, username: "me" });
    expect(loadPlatform(s)).toBe("sleeper");
  });

  it("changes nothing for a Sleeper league when no username is known", () => {
    const s = new Memory();
    saveSetup(s, { ...DEFAULT_SETUP, source: { kind: "sleeper", id: SLEEPER } });
    sendLeagueToLeaguePage(s);
    expect(loadChoice(s)).toBeNull();
  });

  it("takes the username just typed for a league other than the one chosen there", () => {
    const s = new Memory();
    saveChoice(s, { leagueId: SLEEPER, username: "one" });
    s.setItem(SLEEPER_USER_KEY, "two");
    saveSetup(s, { ...DEFAULT_SETUP, source: { kind: "sleeper", id: "1180000000000000002" } });
    sendLeagueToLeaguePage(s);
    expect(loadChoice(s)).toEqual({ leagueId: "1180000000000000002", username: "two" });
  });

  it("falls back to the League page's username when none was typed", () => {
    const s = new Memory();
    saveChoice(s, { leagueId: SLEEPER, username: "one" });
    saveSetup(s, { ...DEFAULT_SETUP, source: { kind: "sleeper", id: "1180000000000000002" } });
    sendLeagueToLeaguePage(s);
    expect(loadChoice(s)?.username).toBe("one");
  });

  it("keeps the league (and its name) already chosen there", () => {
    const s = new Memory();
    saveChoice(s, { leagueId: SLEEPER, username: "me", name: "Mine" });
    saveSetup(s, { ...DEFAULT_SETUP, source: { kind: "sleeper", id: SLEEPER } });
    sendLeagueToLeaguePage(s);
    expect(loadChoice(s)).toEqual({ leagueId: SLEEPER, username: "me", name: "Mine" });
  });
});

describe("choosing on the League page", () => {
  it("keeps the choice there and in Your league", () => {
    const s = new Memory();
    rememberSleeper(s, { leagueId: SLEEPER, username: "me" });
    expect(loadChoice(s)?.leagueId).toBe(SLEEPER);
    expect(loadSetup(s).source).toEqual({ kind: "sleeper", id: SLEEPER });
    rememberEspn(s, "123456");
    expect(s.getItem(ESPN_CHOICE_KEY)).toBe("123456");
    // The ESPN league is only the league in use once the ESPN side is.
    expect(loadSetup(s).source).toEqual({ kind: "sleeper", id: SLEEPER });
    rememberPlatform(s, "espn");
    expect(loadPlatform(s)).toBe("espn");
    expect(loadSetup(s).source).toEqual({ kind: "espn", id: "123456" });
    expect(loadSetup(s).settingsRead).toBe(false);
  });
});

describe("a Yahoo league", () => {
  const YAHOO = "461000006288";

  it("chosen on the League page is Your league too", () => {
    const s = new Memory();
    rememberPlatform(s, "yahoo");
    rememberYahoo(s, { leagueId: YAHOO, name: "Made up" });
    expect(loadSetup(s)).toMatchObject({
      source: { kind: "yahoo", id: YAHOO, name: "Made up" },
      settingsRead: false,
    });
  });

  it("filled in on a prep page is the League page's too, and keeps its name", () => {
    const s = new Memory();
    saveSetup(s, { ...DEFAULT_SETUP, source: { kind: "yahoo", id: YAHOO, name: "Made up" } });
    sendLeagueToLeaguePage(s);
    expect(loadPlatform(s)).toBe("yahoo");
    expect(loadYahooChoice(s)).toMatchObject({ leagueId: YAHOO, name: "Made up" });
    saveSetup(s, { ...DEFAULT_SETUP, source: { kind: "yahoo", id: YAHOO } });
    sendLeagueToLeaguePage(s);
    expect(loadYahooChoice(s)?.name).toBe("Made up");
  });
});
