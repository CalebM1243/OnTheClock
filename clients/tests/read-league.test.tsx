/** The Draft page's list reads a league's settings itself (#3328). */
import { cleanup, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { saveChoice, savePlatform } from "../src/league/load";
import { LeftToDo } from "../src/site/LeftToDo";
import { loadSetup, saveSetup, DEFAULT_SETUP } from "../src/site/league-setup";
import { writeLeagueToSetup } from "../src/site/league-link";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const LEAGUE = "1180000000000000001";
const OTHER = "1180000000000000002";
const UNREAD = /settings weren't read/;

class Memory {
  data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

const READ = {
  league: {
    teams: 10,
    lineup: "1qb",
    scoring: "half",
    bench: 5,
    flex: 2,
    tePremium: 0,
    kicker: true,
    draftType: "snake",
    slot: 4,
    budget: 200,
    reversalRound: 0,
    maxKeepers: 0,
    scoringLeftOut: [],
    catchPoints: null,
    leagueTeams: null,
    leagueBudget: null,
    slots: {},
    passTd: 4,
    draftDate: null,
    drafted: false,
  },
  players: [],
  costSeason: null,
  roundsEarlier: 0,
  leagueName: "Porch League",
};

/** A league chosen on the League page, as that page saves it. */
function chosen(): Memory {
  const store = new Memory();
  saveSetup(store, DEFAULT_SETUP);
  saveChoice(store, { leagueId: LEAGUE, username: "me_1", name: "Porch League" });
  savePlatform(store, "sleeper");
  writeLeagueToSetup(store);
  return store;
}

function server(status = 200) {
  const fetch = vi.fn((url: string) =>
    Promise.resolve({
      status: url.includes("/keepers/sleeper/") ? status : 404,
      json: () => Promise.resolve(status === 200 ? READ : { detail: "Sleeper is unavailable" }),
    }),
  );
  vi.stubGlobal("fetch", fetch);
  return () => fetch.mock.calls.filter(([url]) => url.includes("/keepers/sleeper/")).length;
}

const show = (storage: Memory, league = `sleeper:${LEAGUE}`) =>
  render(<LeftToDo storage={storage} league={league} readToken="" onBoard={() => undefined} />);

const heading = () => screen.findByRole("heading", { level: 2 });

describe("the list for a league whose settings are unread", () => {
  it("reads them once and never says they weren't read", async () => {
    const reads = server();
    const store = chosen();
    expect(loadSetup(store).settingsRead).toBe(false);
    const { container } = show(store);
    expect(container.textContent).toBe("");
    expect((await heading()).textContent).toMatch(/left to do/);
    expect(container.textContent).not.toMatch(UNREAD);
    expect(loadSetup(store)).toMatchObject({ settingsRead: true, teams: 10, scoring: "half" });
    expect(reads()).toBe(1);
    cleanup();
    show(store);
    await heading();
    expect(reads()).toBe(1);
  });

  it("stays as it was when the read fails, and asks only once", async () => {
    const reads = server(503);
    const store = chosen();
    const { container } = show(store);
    await waitFor(() => expect(container.textContent).toMatch(UNREAD));
    expect(loadSetup(store).settingsRead).toBe(false);
    expect(reads()).toBe(1);
  });

  it("asks nothing without a username", async () => {
    const reads = server();
    const store = new Memory();
    const source = { kind: "sleeper", id: LEAGUE } as const;
    saveSetup(store, { ...DEFAULT_SETUP, source, platform: "sleeper", settingsRead: false });
    const { container } = show(store);
    await waitFor(() => expect(container.textContent).toMatch(UNREAD));
    expect(reads()).toBe(0);
  });

  it("lets what was typed while the answer was on its way win", async () => {
    const store = chosen();
    vi.stubGlobal("fetch", () => {
      saveSetup(store, { ...loadSetup(store), teams: 14, settingsRead: true });
      return Promise.resolve({ status: 200, json: () => Promise.resolve(READ) });
    });
    show(store);
    await heading();
    expect(loadSetup(store)).toMatchObject({ teams: 14, scoring: DEFAULT_SETUP.scoring });
  });

  it("reads nothing for a league that is not the one in use", async () => {
    const reads = server();
    const store = chosen();
    show(store, `sleeper:${OTHER}`);
    await heading();
    expect(reads()).toBe(0);
    expect(loadSetup(store).source).toMatchObject({ id: LEAGUE });
  });
});
