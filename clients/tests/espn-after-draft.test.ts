/** An ESPN draft ends: the league is read at once, and while ESPN still shows no
 * rosters, again after 1, 3 and 10 minutes (#1695). A fake clock, storage and reader. */
import { describe, expect, it } from "vitest";

import {
  AFTER_DRAFT_DONE_MS,
  BackgroundLeagues,
  type BackgroundDeps,
} from "../src/extension/espn-background";
import {
  ENABLED_KEY,
  LEAGUES_KEY,
  STOPPED_BY_PERSON,
  readLeagues,
} from "../src/extension/espn-background-state";
import type { ReadKind, ReadReport } from "../src/extension/espn-league";

class Store {
  data: Record<string, unknown> = {};
  get(keys: string[]): Promise<Record<string, unknown>> {
    return Promise.resolve(
      Object.fromEntries(keys.filter((k) => k in this.data).map((k) => [k, this.data[k]])),
    );
  }
  set(items: Record<string, unknown>): Promise<void> {
    Object.assign(this.data, JSON.parse(JSON.stringify(items)) as Record<string, unknown>);
    return Promise.resolve();
  }
}

const MIN = 60_000;
const FULL: ReadReport = { kind: "sent", text: "sent", historySent: false };
const EMPTY: ReadReport = { ...FULL, empty: true };
const failed = (kind: ReadKind): ReadReport => ({ kind, text: kind, historySent: false });

function setup() {
  const local = new Store();
  const session = new Store();
  let now = Date.UTC(2026, 7, 31, 2, 0);
  const state = { signedIn: true, drafting: false, answer: FULL };
  const reads: string[] = [];
  const alarms: number[] = [];
  let during: (() => Promise<void>) | null = null;
  const deps: BackgroundDeps = {
    local,
    session,
    now: () => now,
    signedIn: () => Promise.resolve(state.signedIn),
    draftOpen: () => Promise.resolve(state.drafting),
    mayRead: () => Promise.resolve(true),
    read: async (league, history) => {
      reads.push(`${league.leagueId}:${league.teamId}${history ? ":history" : ""}`);
      await during?.();
      return state.answer;
    },
    log: () => undefined,
    alarm: (when) => alarms.push(when),
  };
  const bg = new BackgroundLeagues(deps);
  return {
    bg,
    deps,
    local,
    state,
    reads,
    alarms,
    now: () => now,
    advance: (ms: number) => (now += ms),
    whileReading: (run: () => Promise<void>) => (during = run),
    kept: () => readLeagues(local.data[LEAGUES_KEY]),
    end: (league = "7") => bg.afterDraft(league, 2026, 3),
  };
}

describe("the reads after a draft", () => {
  it("reads at once and remembers a league it found the team in", async () => {
    const t = setup();
    await t.end();
    expect(t.reads).toEqual(["7:3"]);
    expect(t.kept()).toMatchObject([{ leagueId: "7", teamId: 3, lastSentAt: t.now() }]);
    expect(t.alarms).toEqual([]);
  });

  it("asks again after 1, 3 and 10 minutes while ESPN shows no rosters, then no more", async () => {
    const t = setup();
    t.state.answer = EMPTY;
    await t.end();
    expect(t.alarms).toEqual([t.now() + MIN]);
    for (const [wait, count] of [
      [MIN, 2],
      [3 * MIN, 3],
      [10 * MIN, 4],
    ] as const) {
      t.advance(wait - 1);
      await t.bg.wake();
      expect(t.reads).toHaveLength(count - 1);
      t.advance(1);
      await t.bg.wake();
      expect(t.reads).toHaveLength(count);
    }
    t.advance(9 * MIN);
    await t.bg.wake();
    expect(t.reads).toHaveLength(4);
  });

  it("stops asking once the rosters are there", async () => {
    const t = setup();
    t.state.answer = EMPTY;
    await t.end();
    t.state.answer = FULL;
    t.advance(MIN);
    await t.bg.wake();
    t.advance(3 * MIN);
    await t.bg.wake();
    expect(t.reads).toHaveLength(2);
  });

  it("carries on in a new worker", async () => {
    const t = setup();
    t.state.answer = EMPTY;
    await t.end();
    t.advance(5 * MIN);
    await new BackgroundLeagues(t.deps).wake();
    expect(t.reads).toHaveLength(2);
  });

  it("reads once for two tabs in one room", async () => {
    const t = setup();
    await Promise.all([t.end(), t.end()]);
    await t.end();
    expect(t.reads).toEqual(["7:3"]);
    t.advance(AFTER_DRAFT_DONE_MS);
    await t.end();
    expect(t.reads).toHaveLength(2);
  });

  it("does not remember a league it could not find the team in, such as a mock", async () => {
    for (const kind of ["gone", "team-gone", "auth"] as const) {
      const t = setup();
      t.state.answer = failed(kind);
      await t.end();
      t.advance(MIN);
      await t.bg.wake();
      expect(t.reads).toHaveLength(1);
      expect(t.kept()).toEqual([]);
    }
  });

  it("asks again after a read that failed, without keeping the league yet", async () => {
    const t = setup();
    t.state.answer = failed("failed");
    await t.end();
    expect(t.kept()).toEqual([]);
    t.state.answer = FULL;
    t.advance(MIN);
    await t.bg.wake();
    expect(t.kept()).toHaveLength(1);
  });

  it("reads nothing with the switch off or nobody signed in", async () => {
    const off = setup();
    await off.local.set({ [ENABLED_KEY]: false });
    await off.end();
    const out = setup();
    out.state.signedIn = false;
    await out.end();
    out.state.signedIn = true;
    await out.bg.wake();
    expect([...off.reads, ...out.reads]).toEqual([]);
  });

  it("waits while another draft is going", async () => {
    const t = setup();
    t.state.drafting = true;
    await t.end();
    expect(t.reads).toEqual([]);
    t.state.drafting = false;
    await t.bg.wake();
    expect(t.reads).toEqual(["7:3"]);
  });

  it("drops the waiting reads when the draft is undone, even mid-read", async () => {
    const t = setup();
    t.whileReading(() => t.bg.draftResumed("7"));
    await t.end();
    expect(t.kept()).toEqual([]);
    t.advance(MIN);
    await t.bg.wake();
    expect(t.reads).toHaveLength(1);
  });

  it("keeps nothing when the person signs out mid-read", async () => {
    const t = setup();
    t.whileReading(() => t.bg.clear());
    await t.end();
    expect(t.kept()).toEqual([]);
  });

  it("leaves a league the person stopped alone", async () => {
    const t = setup();
    const league = { leagueId: "7", season: 2026, teamId: 3, problem: STOPPED_BY_PERSON };
    await t.local.set({ [LEAGUES_KEY]: [{ ...league, lastSentAt: null, lastHistoryAt: null }] });
    await t.end();
    expect(t.reads).toEqual([]);
  });
});

describe("the page's other link still counts as drafting when the room ends", () => {
  it("reads as soon as no draft is going", async () => {
    const t = setup();
    t.state.drafting = true;
    await t.end();
    t.state.drafting = false;
    await t.bg.lookAgain();
    expect(t.reads).toEqual(["7:3"]);
  });
});
