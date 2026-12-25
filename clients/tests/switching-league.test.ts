/** What is left behind when the league changes, or the person signs out, while a league's
 * draft day is still being read. */
import { describe, expect, it } from "vitest";

import { loadDraftDay, type DraftDayAsk } from "../src/league/draft-day";
import type { LeagueFetch } from "../src/league/load";
import { rememberEspn, rememberPlatform, rememberSleeper } from "../src/site/league-link";
import { loadSetup, SETUP_KEY } from "../src/site/league-setup";
import { loadReady } from "../src/site/ready";
import { clearSavedLeague, FORGOTTEN_KEY } from "../src/site/saved-league";

const SERVER = "https://x.test";
const FIRST = "1180208371531350016";
const SECOND = "1180208371531350017";
const ESPN = "1754690";
const NOW = Date.UTC(2027, 7, 15, 12);

class Store {
  readonly data = new Map<string, string>();
  getItem = (key: string): string | null => this.data.get(key) ?? null;
  setItem = (key: string, value: string): void => void this.data.set(key, value);
  removeItem = (key: string): void => void this.data.delete(key);
}

const sleeperRead = (over: object = {}) => ({
  league: {
    teams: 12,
    scoring: "ppr",
    lineup: "1qb",
    flex: 1,
    bench: 6,
    kicker: true,
    tePremium: 0,
    passTd: 4,
    draftType: "snake",
    budget: 200,
    slot: 3,
    slots: {},
    draftDate: NOW,
    drafted: false,
    scoringLeftOut: [],
    ...over,
  },
  players: [],
});

const espnRead = [
  { leagueId: ESPN, name: "Office", teams: 10, draftType: "snake", draftSlot: 4, slots: { QB: 1 } },
];

/** A server whose answers wait until `answer` is called. */
function held(over: object = {}) {
  const waiting: (() => void)[] = [];
  const fetch: LeagueFetch = (url) =>
    new Promise((done) => {
      const body = url.includes("/keepers/sleeper/")
        ? sleeperRead(over)
        : url.endsWith("/practice/espn-leagues")
          ? espnRead
          : [];
      waiting.push(() => done({ status: 200, json: () => Promise.resolve(body) }));
    });
  return { fetch, answer: () => waiting.splice(0).forEach((go) => go()) };
}

const read = (storage: Store, fetch: LeagueFetch, league: DraftDayAsk["league"]) =>
  loadDraftDay({ fetch, serverUrl: SERVER, token: "", storage, now: () => NOW, league });

const first = { kind: "sleeper", id: FIRST, user: "me" } as const;

/** The League page's own way to choose a Sleeper league. */
function choose(storage: Store, leagueId: string, username = "me"): void {
  rememberSleeper(storage, { leagueId, username, name: `League ${leagueId.slice(-1)}` });
  rememberPlatform(storage, "sleeper");
}

describe("a draft day that is read slowly", () => {
  it("does not put the league before back as Your league", async () => {
    const storage = new Store();
    const server = held();
    choose(storage, FIRST);
    const reading = read(storage, server.fetch, first);
    choose(storage, SECOND);
    server.answer();
    expect((await reading)?.setup.slot).toBe(3);
    expect(loadSetup(storage).source).toMatchObject({ kind: "sleeper", id: SECOND });
  });

  it("does not put an ESPN league back either", async () => {
    const storage = new Store();
    const server = held();
    rememberPlatform(storage, "espn");
    rememberEspn(storage, ESPN);
    const reading = read(storage, server.fetch, { kind: "espn", id: ESPN });
    choose(storage, SECOND);
    server.answer();
    expect((await reading)?.setup.slot).toBe(4);
    expect(loadSetup(storage).source).toMatchObject({ kind: "sleeper", id: SECOND });
  });

  it("keeps nothing after the person signed out", async () => {
    const storage = new Store();
    const server = held();
    choose(storage, FIRST);
    const reading = read(storage, server.fetch, first);
    clearSavedLeague(storage);
    server.answer();
    await reading;
    expect([...storage.data.keys()]).toEqual([FORGOTTEN_KEY]); // a count, nothing about anyone
  });

  it("still fills in Your league when it stayed the chosen one", async () => {
    const storage = new Store();
    const server = held();
    choose(storage, FIRST);
    const reading = read(storage, server.fetch, first);
    server.answer();
    await reading;
    expect(loadSetup(storage)).toMatchObject({
      settingsRead: true,
      slot: 3,
      source: { id: FIRST },
    });
    expect(loadReady(storage).facts[`sleeper:${FIRST}`]?.dateMs).toBe(NOW);
  });

  it("fills in Your league when the League page opened on a league nobody chose", async () => {
    const storage = new Store();
    const server = held();
    const reading = read(storage, server.fetch, { kind: "espn", id: ESPN });
    server.answer();
    await reading;
    expect(storage.getItem(SETUP_KEY)).not.toBeNull();
    expect(loadSetup(storage).source).toMatchObject({ kind: "espn", id: ESPN });
  });
});

describe("the league before", () => {
  it("leaves no draft spot under the next league's name", async () => {
    const storage = new Store();
    const server = held();
    choose(storage, FIRST);
    const reading = read(storage, server.fetch, first);
    server.answer();
    await reading;
    expect(loadSetup(storage).slot).toBe(3);
    choose(storage, SECOND);
    expect(loadSetup(storage)).toMatchObject({ slot: 0, settingsRead: false });
  });
});
