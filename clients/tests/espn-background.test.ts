/** Keeping opened ESPN leagues current with no tab open: the schedule, the rules for
 * stopping, and what is kept. A fake clock, fake storage and a fake reader. */
import { describe, expect, it } from "vitest";

import {
  BACKGROUND_ALARM,
  BACKOFF_MS,
  BackgroundLeagues,
  BUSY_KEY,
  HISTORY_MS,
  MAX_BUSY_MS,
  NORMAL_MS,
  PEAK_MS,
  WAITS_KEY,
  WAKE_MINUTES,
  backoff,
  isPeak,
  seasonEnd,
  type BackgroundDeps,
} from "../src/extension/espn-background";
import {
  ENABLED_KEY,
  LEAGUES_KEY,
  MAX_LEAGUES,
  STOPPED_BY_PERSON,
  afterVisit,
  ago,
  leagueRows,
  readLeagues,
  type RememberedLeague,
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
    // like chrome.storage: values are copied, so later changes don't leak in
    Object.assign(this.data, JSON.parse(JSON.stringify(items)) as Record<string, unknown>);
    return Promise.resolve();
  }
}

// Thursday 2026-12-24 15:00 UTC is 10:00 Eastern: peak. Wednesday 2026-12-23 is not.
const THURSDAY = Date.UTC(2026, 11, 24, 15, 0);
const WEDNESDAY = Date.UTC(2026, 11, 23, 15, 0);
const MIN = 60_000;
const HOUR_MS = 3_600_000;

function report(kind: ReadKind, historySent = false): ReadReport {
  return { kind, text: kind, historySent };
}

function setup(start = WEDNESDAY) {
  const local = new Store();
  const session = new Store();
  let now = start;
  let signedIn = true;
  let draft = false;
  let permitted = true;
  const reads: { id: string; history: boolean }[] = [];
  let answer: (id: string, history: boolean) => ReadReport | Promise<ReadReport> = (_id, h) =>
    report("sent", h);
  const logs: string[] = [];
  const deps: BackgroundDeps = {
    local,
    session,
    now: () => now,
    mayRead: () => Promise.resolve(permitted),
    signedIn: () => Promise.resolve(signedIn),
    draftOpen: () => Promise.resolve(draft),
    read: (league, history) => {
      reads.push({ id: league.leagueId, history });
      return Promise.resolve(answer(league.leagueId, history));
    },
    log: (text) => logs.push(text),
  };
  const bg = new BackgroundLeagues(deps);
  return {
    bg,
    local,
    session,
    reads,
    logs,
    at: (time: number) => (now = time),
    advance: (ms: number) => (now += ms),
    now: () => now,
    signOut: () => (signedIn = false),
    permit: (on: boolean) => (permitted = on),
    draft: (open: boolean) => (draft = open),
    answer: (fn: typeof answer) => (answer = fn),
    visit: (leagueId = "111", teamId = 3, season = 2026) =>
      bg.visited({ leagueId, season, teamId }),
    stored: () => readLeagues(local.data[LEAGUES_KEY]),
  };
}

describe("when to read", () => {
  it("reads every 30 minutes, but not before", async () => {
    const t = setup();
    await t.visit();
    // a first visit: the tab is still reading it, nothing is read now, history included
    expect(await t.bg.wake()).toBe("done");
    expect(t.reads).toEqual([]);
    t.advance(29 * MIN);
    await t.bg.wake();
    expect(t.reads).toHaveLength(0);
    t.advance(1 * MIN);
    await t.bg.wake();
    expect(t.reads).toEqual([{ id: "111", history: true }]); // its history was never sent
    t.advance(29 * MIN);
    await t.bg.wake();
    expect(t.reads).toHaveLength(1);
    t.advance(1 * MIN);
    await t.bg.wake();
    expect(t.reads[1]).toEqual({ id: "111", history: false });
  });

  it("reads every 15 minutes on game days between 9 AM and 9 PM Eastern", async () => {
    const t = setup(THURSDAY);
    await t.visit();
    t.advance(15 * MIN);
    await t.bg.wake();
    expect(t.reads).toHaveLength(1);
    expect(PEAK_MS).toBe(15 * MIN);
    expect(NORMAL_MS).toBe(30 * MIN);
  });

  it("knows the game-day window in Eastern time, summer and winter", () => {
    // Sunday 2026-12-27: 14:00 UTC is 9:00 EST (peak), 13:59 is not; 02:00 UTC Monday is 9 PM.
    expect(isPeak(Date.UTC(2026, 11, 27, 14, 0))).toBe(true);
    expect(isPeak(Date.UTC(2026, 11, 27, 13, 59))).toBe(false);
    expect(isPeak(Date.UTC(2026, 11, 28, 1, 59))).toBe(true);
    expect(isPeak(Date.UTC(2026, 11, 28, 2, 0))).toBe(false);
    // Summer (EDT): Sunday 2026-09-13 13:00 UTC is 9:00 EDT.
    expect(isPeak(Date.UTC(2026, 8, 13, 13, 0))).toBe(true);
    expect(isPeak(Date.UTC(2026, 8, 13, 12, 59))).toBe(false);
    // Tuesday and Wednesday and Friday are never peak.
    for (const day of [22, 23, 25]) expect(isPeak(Date.UTC(2026, 11, day, 16, 0))).toBe(false);
    for (const day of [24, 26, 27, 28]) expect(isPeak(Date.UTC(2026, 11, day, 16, 0))).toBe(true);
  });

  it("notes a tab's history only for the season kept", async () => {
    const t = setup();
    await t.visit("111", 3, 2026);
    await t.bg.historySentFromTab("111", 2024);
    expect(t.stored()[0]?.lastHistoryAt).toBeNull();
    await t.bg.historySentFromTab("111", 2026);
    expect(t.stored()[0]?.lastHistoryAt).toBe(t.now());
  });

  it("skips a league a tab sent lately", async () => {
    const t = setup();
    await t.visit(); // the tab's send is the visit
    t.advance(10 * MIN);
    await t.bg.historySentFromTab("111", 2026);
    await t.bg.wake();
    expect(t.reads).toEqual([]);
  });

  it("asks for no history in the minutes after a tab sent the league", async () => {
    const t = setup();
    await t.visit();
    t.advance(10 * MIN);
    await t.bg.wake();
    expect(t.reads).toEqual([]);
  });

  it("reads the history once a day, for one league per wake", async () => {
    const t = setup();
    await t.visit("111");
    await t.visit("222");
    t.advance(31 * MIN);
    await t.bg.wake();
    // the newest visit first, with its history; the other league has waivers only
    expect(t.reads).toEqual([
      { id: "222", history: true },
      { id: "111", history: false },
    ]);
    t.advance(31 * MIN);
    await t.bg.wake();
    expect(t.reads.slice(2)).toEqual([
      { id: "222", history: false },
      { id: "111", history: true },
    ]);
    // then not again for a day
    t.advance(HISTORY_MS - 70 * MIN);
    t.reads.length = 0;
    await t.bg.wake();
    expect(t.reads.every((r) => !r.history)).toBe(true);
    t.advance(2 * 3_600_000);
    t.reads.length = 0;
    await t.bg.wake();
    expect(t.reads.filter((r) => r.history)).toHaveLength(1);
  });

  it("asks for the history again in an hour when only the waivers went", async () => {
    const t = setup();
    await t.visit();
    t.answer(() => report("sent", false));
    t.advance(31 * MIN);
    await t.bg.wake();
    expect(t.reads).toEqual([{ id: "111", history: true }]);
    t.advance(31 * MIN);
    await t.bg.wake();
    expect(t.reads[1]).toEqual({ id: "111", history: false });
    t.advance(31 * MIN);
    await t.bg.wake();
    expect(t.reads[2]).toEqual({ id: "111", history: true });
  });

  it("reads one league at a time, in order", async () => {
    const t = setup();
    await t.visit("111");
    await t.visit("222");
    t.advance(31 * MIN);
    let inside = 0;
    let most = 0;
    t.answer(async () => {
      inside++;
      most = Math.max(most, inside);
      await Promise.resolve();
      inside--;
      return report("sent", true);
    });
    await t.bg.wake();
    expect(most).toBe(1);
    expect(t.reads).toHaveLength(2);
  });

  it("two wakes at once give one read", async () => {
    const t = setup();
    await t.visit();
    t.advance(31 * MIN);
    const [a, b] = await Promise.all([t.bg.wake(), t.bg.wake()]);
    expect([a, b]).toEqual(["done", "done"]);
    expect(t.reads).toHaveLength(1);
  });
});

describe("a person's stop, the switch and signing out during a wake", () => {
  async function threeDue() {
    const t = setup();
    for (const id of ["1", "2", "3"]) await t.visit(id);
    t.advance(31 * MIN);
    return t;
  }

  it("a Stop pressed while another league is read ends that league's read", async () => {
    const t = await threeDue();
    t.answer(async (id) => {
      if (id === "3") {
        const all = t.stored();
        await t.local.set({
          [LEAGUES_KEY]: all.map((l) =>
            l.leagueId === "1" ? { ...l, problem: STOPPED_BY_PERSON } : l,
          ),
        });
      }
      return report("sent", false);
    });
    await t.bg.wake();
    expect(t.reads.map((r) => r.id)).toEqual(["3", "2"]);
  });

  it("the switch turned off while a league is read ends the wake", async () => {
    const t = await threeDue();
    t.answer(async (id) => {
      if (id === "3") await t.local.set({ [ENABLED_KEY]: false });
      return report("sent", false);
    });
    expect(await t.bg.wake()).toBe("off");
    expect(t.reads.map((r) => r.id)).toEqual(["3"]);
  });

  it("signing out while a league is read ends the wake", async () => {
    const t = await threeDue();
    t.answer(() => {
      t.signOut();
      return report("sent", false);
    });
    expect(await t.bg.wake()).toBe("signed-out");
    expect(t.reads).toHaveLength(1);
  });
});

describe("a stop that lasts, and old seasons", () => {
  it("keeps Stopped by you over a repeat send of the same open page", async () => {
    const t = setup();
    await t.visit();
    const [league] = t.stored();
    await t.local.set({ [LEAGUES_KEY]: [{ ...league, problem: STOPPED_BY_PERSON }] });
    t.advance(31 * MIN);
    await t.bg.visited({ leagueId: "111", season: 2026, teamId: 3 }, false);
    expect(t.stored()[0]?.problem).toBe(STOPPED_BY_PERSON);
    expect(t.stored()[0]?.lastSentAt).toBe(t.now());
    // opening the league again is a new visit and ends the stop
    await t.bg.visited({ leagueId: "111", season: 2026, teamId: 3 }, true);
    expect(t.stored()[0]?.problem).toBeNull();
  });

  it("any send that works ends another stop, such as a refused login", async () => {
    const t = setup();
    await t.visit();
    const [league] = t.stored();
    await t.local.set({
      [LEAGUES_KEY]: [{ ...league, problem: "ESPN did not accept the login." }],
    });
    await t.bg.visited({ leagueId: "111", season: 2026, teamId: 3 }, false);
    expect(t.stored()[0]?.problem).toBeNull();
  });

  it("a look at an old season does not replace this year's league", async () => {
    const t = setup();
    await t.visit("111", 3, 2026);
    const before = t.stored();
    await t.bg.visited({ leagueId: "111", season: 2024, teamId: 9 });
    expect(t.stored()).toEqual(before);
    // nor a league whose season is over, with no entry yet
    await t.bg.visited({ leagueId: "222", season: 2025, teamId: 1 });
    expect(t.stored().map((l) => l.leagueId)).toEqual(["111"]);
    // a later season does replace it
    await t.bg.visited({ leagueId: "111", season: 2027, teamId: 3 });
    expect(t.stored()[0]?.season).toBe(2027);
  });
});

describe("a league does not outlive its sign-in", () => {
  it("a wake an hour after the key changed reads nothing", async () => {
    const t = setup();
    await t.visit();
    await t.bg.clear(); // what the worker does when another key or server is saved
    t.advance(HOUR_MS);
    expect(await t.bg.wake()).toBe("done");
    expect(t.reads).toEqual([]);
  });

  it("a send answered after the sign-in changed leaves the list empty", async () => {
    const t = setup();
    let same = true;
    const stillValid = () => Promise.resolve(same);
    await t.bg.visited({ leagueId: "111", season: 2026, teamId: 3 }, true, stillValid);
    expect(t.stored()).toHaveLength(1);
    await t.bg.clear();
    same = false; // the key changed while the send was under way
    await t.bg.visited({ leagueId: "111", season: 2026, teamId: 3 }, true, stillValid);
    await t.bg.historySentFromTab("111", 2026, stillValid);
    expect(t.stored()).toEqual([]);
  });

  it("a read that finishes after the leagues were cleared adds nothing back", async () => {
    const t = setup();
    await t.visit();
    t.advance(31 * MIN);
    t.answer(async () => {
      await t.bg.clear();
      return report("sent", true);
    });
    await t.bg.wake();
    expect(t.stored()).toEqual([]);
    t.answer(() => report("auth"));
    await t.visit("222");
    await t.bg.clear();
    expect(t.stored()).toEqual([]);
  });
});

describe("when not to read", () => {
  it("does nothing while a draft page is connected or open", async () => {
    const t = setup();
    await t.visit();
    t.advance(31 * MIN);
    t.draft(true);
    expect(await t.bg.wake()).toBe("draft");
    expect(t.reads).toEqual([]);
    t.draft(false);
    await t.bg.wake();
    expect(t.reads).toHaveLength(1);
  });

  it("stops between leagues when a draft page opens during a wake", async () => {
    const t = setup();
    await t.visit("111");
    await t.visit("222");
    t.advance(31 * MIN);
    t.answer(() => {
      t.draft(true);
      return report("sent", true);
    });
    expect(await t.bg.wake()).toBe("draft");
    expect(t.reads).toHaveLength(1);
  });

  it("does nothing when switched off, and again when switched back on", async () => {
    const t = setup();
    await t.visit();
    await t.local.set({ [ENABLED_KEY]: false });
    t.advance(31 * MIN);
    expect(await t.bg.wake()).toBe("off");
    expect(t.reads).toEqual([]);
    await t.local.set({ [ENABLED_KEY]: true });
    await t.bg.wake();
    expect(t.reads).toHaveLength(1);
  });

  it("remembers no visit while switched off", async () => {
    const t = setup();
    await t.local.set({ [ENABLED_KEY]: false });
    await t.visit();
    expect(t.stored()).toEqual([]);
  });

  it("does nothing once signed out, and signing out forgets the leagues", async () => {
    const t = setup();
    await t.visit();
    t.advance(31 * MIN);
    t.signOut();
    expect(await t.bg.wake()).toBe("signed-out");
    expect(t.reads).toEqual([]);
    await t.bg.clear();
    expect(t.stored()).toEqual([]);
  });

  it("reads a league only for the season it was visited in", async () => {
    const t = setup();
    await t.visit("111", 3, 2026);
    t.at(seasonEnd(2026) + MIN);
    await t.bg.wake();
    expect(t.reads).toEqual([]);
    expect(t.stored()[0]?.problem).toBe("Season over.");
    // a new visit next season starts it again, with no old history
    await t.visit("111", 3, 2027);
    expect(t.stored()[0]).toMatchObject({ season: 2027, problem: null, lastHistoryAt: null });
  });

  it("stops a league when the read says the season is over", async () => {
    const t = setup();
    await t.visit();
    t.advance(31 * MIN);
    t.answer(() => report("season-over", true));
    await t.bg.wake();
    expect(t.stored()[0]?.problem).toBe("Season over.");
    t.advance(31 * MIN);
    await t.bg.wake();
    expect(t.reads).toHaveLength(1);
  });

  it("tries the final's history again when its send failed, then stops", async () => {
    const t = setup();
    await t.visit();
    t.advance(31 * MIN);
    let sent = false;
    t.answer(() => {
      const ok = sent;
      sent = true;
      return report("season-over", ok);
    });
    await t.bg.wake();
    expect(t.stored()[0]?.problem).toBeNull(); // not marked: the final is not on the server
    t.advance(5 * MIN);
    await t.bg.wake();
    expect(t.reads).toHaveLength(1); // waits for the back-off, not the next wake
    t.advance(26 * MIN);
    await t.bg.wake();
    expect(t.reads).toHaveLength(2);
    expect(t.stored()[0]?.problem).toBe("Season over.");
    t.advance(HOUR_MS * 3);
    await t.bg.wake();
    expect(t.reads).toHaveLength(2);
  });

  it("reads one finished league's final per wake, the next in the next wake", async () => {
    const t = setup();
    for (const id of ["111", "222", "333"]) await t.visit(id);
    t.advance(31 * MIN);
    t.answer((_id, history) => ({
      ...report("season-over", history),
      ...(history ? {} : { deferred: true as const }),
    }));
    const marked = () => t.stored().filter((l) => l.problem === "Season over.").length;
    await t.bg.wake();
    expect(t.reads.filter((r) => r.history)).toHaveLength(1);
    expect(marked()).toBe(1);
    expect((await t.session.get([WAITS_KEY]))[WAITS_KEY]).toEqual({}); // a deferral is no failure
    await t.bg.wake();
    expect(t.reads.filter((r) => r.history)).toHaveLength(2);
    expect(marked()).toBe(2);
    await t.bg.wake();
    expect(marked()).toBe(3);
    const reads = t.reads.length;
    await t.bg.wake();
    expect(t.reads).toHaveLength(reads);
  });

  it("gives up on the final's history a week after the last send", async () => {
    const t = setup();
    await t.visit();
    t.answer(() => report("season-over", false));
    let rounds = 0;
    for (let i = 0; i < 60 && t.stored()[0]?.problem === null; i++) {
      t.advance(4 * HOUR_MS + MIN);
      await t.bg.wake();
      rounds++;
    }
    expect(t.stored()[0]?.problem).toBe("Season over.");
    expect(rounds).toBeLessThanOrEqual(7 * 6 + 2);
    const reads = t.reads.length;
    t.advance(24 * HOUR_MS);
    await t.bg.wake();
    expect(t.reads).toHaveLength(reads);
  });

  it("does not break a league marked season over by the old version", async () => {
    const t = setup();
    await t.visit();
    await t.local.set({
      [LEAGUES_KEY]: [{ ...t.stored()[0], problem: "Season over." }],
    });
    t.advance(31 * MIN);
    await t.bg.wake();
    expect(t.reads).toEqual([]);
    expect(t.stored()[0]?.problem).toBe("Season over.");
  });
});

describe("stopping a league", () => {
  it.each([
    ["auth", /did not accept the login/],
    ["gone", /no such league/],
    ["team-gone", /not in this league/],
  ] as const)("a %s read stops it until the next visit", async (kind, text) => {
    const t = setup();
    await t.visit();
    t.advance(31 * MIN);
    t.answer(() => report(kind));
    await t.bg.wake();
    expect(t.stored()[0]?.problem).toMatch(text);
    t.advance(24 * 3_600_000);
    await t.bg.wake();
    expect(t.reads).toHaveLength(1); // not tried again
    await t.visit(); // the person opens the league
    expect(t.stored()[0]?.problem).toBeNull();
    t.advance(31 * MIN);
    t.answer((_id, h) => report("sent", h));
    await t.bg.wake();
    expect(t.reads).toHaveLength(2);
  });

  it("a league stopped from the settings page is not read", async () => {
    const t = setup();
    await t.visit();
    const [league] = t.stored();
    await t.local.set({ [LEAGUES_KEY]: [{ ...league, problem: STOPPED_BY_PERSON }] });
    t.advance(31 * MIN);
    await t.bg.wake();
    expect(t.reads).toEqual([]);
  });

  it("another failure waits 30 minutes, then 1, 2 and 4 hours, and 4 after that", async () => {
    const t = setup();
    await t.visit();
    t.advance(31 * MIN);
    t.answer(() => report("failed"));
    const gaps: number[] = [];
    await t.bg.wake(); // the first read, which fails
    for (let i = 0; i < 6; i++) {
      let waited = 0;
      for (;;) {
        t.advance(WAKE_MINUTES * MIN);
        waited += WAKE_MINUTES * MIN;
        const before = t.reads.length;
        await t.bg.wake();
        if (t.reads.length > before) break;
      }
      gaps.push(waited);
    }
    expect(gaps.map((g) => g / MIN)).toEqual([30, 60, 120, 240, 240, 240]);
    expect(BACKOFF_MS.map((m) => m / MIN)).toEqual([30, 60, 120, 240]);
    expect([0, 1, 2, 3, 4, 9].map((n) => backoff(n) / MIN)).toEqual([30, 30, 60, 120, 240, 240]);
  });

  it("a read that works clears the waits", async () => {
    const t = setup();
    await t.visit();
    t.advance(31 * MIN);
    t.answer(() => report("failed"));
    await t.bg.wake();
    expect(t.session.data[WAITS_KEY]).toMatchObject({ "111": { fails: 1 } });
    t.advance(31 * MIN);
    t.answer((_id, h) => report("sent", h));
    await t.bg.wake();
    expect(t.session.data[WAITS_KEY]).toEqual({});
  });

  it("the waits survive a stopped worker (they are in session storage)", async () => {
    const t = setup();
    await t.visit();
    t.advance(31 * MIN);
    t.answer(() => report("failed"));
    await t.bg.wake();
    const again = new BackgroundLeagues({
      local: t.local,
      session: t.session,
      now: () => t.now() + 5 * MIN,
      mayRead: () => Promise.resolve(true),
      signedIn: () => Promise.resolve(true),
      draftOpen: () => Promise.resolve(false),
      read: () => Promise.reject(new Error("must not read")),
      log: () => undefined,
    });
    expect(await again.wake()).toBe("done");
  });
});

describe("the eleventh league and what is kept", () => {
  it("keeps at most 10 leagues and drops the one visited longest ago", async () => {
    const t = setup();
    for (let i = 1; i <= 11; i++) {
      await t.visit(String(i));
      t.advance(MIN);
    }
    expect(t.stored().map((l) => l.leagueId)).toEqual([
      "2",
      "3",
      "4",
      "5",
      "6",
      "7",
      "8",
      "9",
      "10",
      "11",
    ]);
    expect(MAX_LEAGUES).toBe(10);
    // visiting the oldest again keeps it and drops the next
    await t.visit("2");
    await t.visit("12");
    expect(t.stored().map((l) => l.leagueId)).toEqual([
      "4",
      "5",
      "6",
      "7",
      "8",
      "9",
      "10",
      "11",
      "2",
      "12",
    ]);
  });

  it("keeps only the six facts, and no login", async () => {
    const t = setup();
    await t.visit("111", 3, 2026);
    t.advance(31 * MIN);
    await t.bg.wake();
    const raw = t.local.data[LEAGUES_KEY] as Record<string, unknown>[];
    expect(raw).toHaveLength(1);
    expect(Object.keys(raw[0] ?? {}).sort()).toEqual(
      ["lastHistoryAt", "lastSentAt", "leagueId", "problem", "season", "teamId"].sort(),
    );
    const everything = JSON.stringify([t.local.data, t.session.data]);
    expect(everything).not.toMatch(/SWID|swid|espn_s2|cookie|\{[0-9A-F-]{36}\}/i);
  });

  it("drops anything else it finds in storage", () => {
    const raw = [
      {
        leagueId: "1",
        season: 2026,
        teamId: 2,
        lastSentAt: 5,
        lastHistoryAt: null,
        problem: null,
        SWID: "{0A1B2C3D-0000-4000-8000-ABCDEFABCDEF}",
        name: "My league",
      },
      { leagueId: "x", season: 2026, teamId: 2 },
      { leagueId: "2", season: 1999, teamId: 2 },
      { leagueId: "3", season: 2026, teamId: -1 },
      { leagueId: "1", season: 2026, teamId: 9 },
      "nonsense",
      null,
    ];
    const kept = readLeagues(raw);
    expect(kept).toHaveLength(1);
    expect(JSON.stringify(kept)).not.toMatch(/SWID|My league|0A1B/);
    expect(readLeagues("nope")).toEqual([]);
    expect(
      readLeagues(
        Array.from({ length: 30 }, (_, i) => ({ leagueId: String(i), season: 2026, teamId: 1 })),
      ),
    ).toHaveLength(10);
  });

  it("carries a league's history over a visit in the same season only", () => {
    const before: RememberedLeague[] = [
      { leagueId: "1", season: 2026, teamId: 2, lastSentAt: 1, lastHistoryAt: 7, problem: "x" },
    ];
    expect(afterVisit(before, { leagueId: "1", season: 2026, teamId: 4 }, 99)).toEqual([
      { leagueId: "1", season: 2026, teamId: 4, lastSentAt: 99, lastHistoryAt: 7, problem: null },
    ]);
    expect(
      afterVisit(before, { leagueId: "1", season: 2027, teamId: 4 }, 99)[0]?.lastHistoryAt,
    ).toBeNull();
  });

  it("describes each league on the settings page, newest first", () => {
    const now = 10 * 3_600_000;
    const rows = leagueRows(
      [
        {
          leagueId: "1",
          season: 2026,
          teamId: 2,
          lastSentAt: now - 5 * MIN,
          lastHistoryAt: null,
          problem: null,
        },
        {
          leagueId: "2",
          season: 2026,
          teamId: 2,
          lastSentAt: null,
          lastHistoryAt: null,
          problem: "Season over.",
        },
      ],
      now,
    );
    expect(rows.map((r) => r.leagueId)).toEqual(["2", "1"]);
    expect(rows[1]?.text).toBe("League 1 (2026 season): last sent 5 minutes ago.");
    expect(rows[0]).toMatchObject({ stopped: true });
    expect(rows[0]?.text).toContain("last sent not yet. Season over.");
    expect([ago(null, 0), ago(0, 10_000), ago(0, 60 * MIN), ago(0, 49 * 3_600_000)]).toEqual([
      "not yet",
      "just now",
      "1 hour ago",
      "2 days ago",
    ]);
  });
});

describe("a worker that is stopped mid-read", () => {
  it("holds back a reload while reading, for 3 minutes at most", async () => {
    const t = setup();
    expect(await t.bg.isBusy()).toBe(false);
    await t.bg.progress();
    expect(await t.bg.isBusy()).toBe(true);
    t.advance(MAX_BUSY_MS + 1);
    expect(await t.bg.isBusy()).toBe(false);
  });

  it("is busy while a wake runs, and not after", async () => {
    const t = setup();
    await t.visit();
    t.advance(31 * MIN);
    let during: boolean | null = null;
    t.answer(async () => {
      during = await t.bg.isBusy();
      return report("sent", true);
    });
    await t.bg.wake();
    expect(during).toBe(true);
    expect(await t.bg.isBusy()).toBe(false);
  });

  it("starts the half-read league's history again on the next wake, sending nothing half-read", async () => {
    const t = setup();
    await t.visit();
    t.advance(31 * MIN);
    // the worker stops during the read: the promise never settles, nothing is recorded
    t.answer(() => new Promise<ReadReport>(() => undefined));
    void t.bg.wake();
    await Promise.resolve();
    // a new worker (a new object) after the busy mark has run out
    t.advance(MAX_BUSY_MS + MIN);
    const next = new BackgroundLeagues({
      local: t.local,
      session: t.session,
      now: () => t.now(),
      mayRead: () => Promise.resolve(true),
      signedIn: () => Promise.resolve(true),
      draftOpen: () => Promise.resolve(false),
      read: (league, history) => {
        t.reads.push({ id: league.leagueId, history });
        return Promise.resolve(report("sent", history));
      },
      log: () => undefined,
    });
    expect(await next.wake()).toBe("done");
    expect(t.reads.at(-1)).toEqual({ id: "111", history: true });
    expect(t.stored()[0]?.lastHistoryAt).not.toBeNull();
  });

  it("does not start a read while an earlier worker's mark is still running", async () => {
    const t = setup();
    await t.visit();
    t.advance(31 * MIN);
    await t.session.set({ [BUSY_KEY]: t.now() + MIN });
    expect(await t.bg.wake()).toBe("busy");
    expect(t.reads).toEqual([]);
  });
});

describe("the alarm", () => {
  it("wakes every few minutes (the issue's rates need no more)", () => {
    expect(WAKE_MINUTES).toBeGreaterThanOrEqual(1);
    expect(WAKE_MINUTES * MIN).toBeLessThanOrEqual(PEAK_MS / 2);
    expect(BACKGROUND_ALARM).toMatch(/espn/);
  });
});

describe("without Chrome's permission for ESPN (the Web Store build until asked)", () => {
  it("reads nothing with no tab open, but remembers the visit", async () => {
    const t = setup();
    t.permit(false);
    await t.visit();
    t.advance(2 * HOUR_MS);
    expect(await t.bg.wake()).toBe("off");
    expect(t.reads).toEqual([]);
    expect(t.stored().map((league) => league.leagueId)).toEqual(["111"]);
  });

  it("reads once the person has said yes, and stops if they take it back", async () => {
    const t = setup();
    t.permit(false);
    await t.visit();
    t.advance(2 * HOUR_MS);
    t.permit(true);
    expect(await t.bg.wake()).toBe("done");
    expect(t.reads.map((read) => read.id)).toEqual(["111"]);
    t.permit(false);
    t.advance(2 * HOUR_MS);
    expect(await t.bg.wake()).toBe("off");
    expect(t.reads).toHaveLength(1);
  });
});
