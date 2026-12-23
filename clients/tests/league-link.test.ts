/** The League page's own choice and "Your league" name the same league. */
import { describe, expect, it } from "vitest";

import {
  ESPN_CHOICE_KEY,
  loadChoice,
  loadPlatform,
  saveChoice,
  savePlatform,
} from "../src/league/load";
import {
  SLEEPER_USER_KEY,
  adoptLeagueFromSetup,
  leagueOnLeaguePage,
  loadSetupWithLeague,
  rememberEspn,
  rememberPlatform,
  rememberSleeper,
  writeLeagueToSetup,
} from "../src/site/league-link";
import { DEFAULT_SETUP, loadSetup, saveSetup } from "../src/site/league-setup";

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
  it("names the league and keeps the rest of the setup", () => {
    const s = new Memory();
    saveSetup(s, { ...DEFAULT_SETUP, teams: 8 });
    saveChoice(s, { leagueId: SLEEPER, username: "me" });
    writeLeagueToSetup(s);
    expect(loadSetup(s)).toMatchObject({ teams: 8, source: { kind: "sleeper", id: SLEEPER } });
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
    expect(() => adoptLeagueFromSetup(blocked)).not.toThrow();
  });

  it("fills a setup that names none from the League page", () => {
    const s = new Memory();
    saveChoice(s, { leagueId: SLEEPER, username: "me" });
    expect(loadSetupWithLeague(s).source).toEqual({ kind: "sleeper", id: SLEEPER });
    expect(loadSetup(s).source).toEqual({ kind: "sleeper", id: SLEEPER });
    // One that names a league is left as it is.
    saveChoice(s, { leagueId: "1180000000000000002", username: "me" });
    expect(loadSetupWithLeague(s).source).toEqual({ kind: "sleeper", id: SLEEPER });
  });
});

describe("opening the League page from Your league", () => {
  it("opens the ESPN league the setup names", () => {
    const s = new Memory();
    saveSetup(s, { ...DEFAULT_SETUP, source: { kind: "espn", id: "123456" } });
    adoptLeagueFromSetup(s);
    expect(loadPlatform(s)).toBe("espn");
    expect(s.getItem(ESPN_CHOICE_KEY)).toBe("123456");
  });

  it("opens the Sleeper league with the username already known", () => {
    const s = new Memory();
    s.setItem(SLEEPER_USER_KEY, " me ");
    saveSetup(s, { ...DEFAULT_SETUP, source: { kind: "sleeper", id: SLEEPER } });
    adoptLeagueFromSetup(s);
    expect(loadChoice(s)).toEqual({ leagueId: SLEEPER, username: "me" });
    expect(loadPlatform(s)).toBe("sleeper");
  });

  it("changes nothing for a Sleeper league when no username is known", () => {
    const s = new Memory();
    saveSetup(s, { ...DEFAULT_SETUP, source: { kind: "sleeper", id: SLEEPER } });
    adoptLeagueFromSetup(s);
    expect(loadChoice(s)).toBeNull();
  });

  it("keeps the league (and its name) already chosen there", () => {
    const s = new Memory();
    saveChoice(s, { leagueId: SLEEPER, username: "me", name: "Mine" });
    saveSetup(s, { ...DEFAULT_SETUP, source: { kind: "sleeper", id: SLEEPER } });
    adoptLeagueFromSetup(s);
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
  });
});
