/** The worker's wiring around the background reads (espn-background-wiring.ts). */
import { describe, expect, it, vi } from "vitest";

import { BACKGROUND_ALARM, WAKE_MINUTES } from "../src/extension/espn-background";
import {
  DraftPages,
  ensureAlarm,
  onStorageChange,
  readInBackground,
  reloadBusy,
  rememberFromSend,
  sameSignIn,
} from "../src/extension/espn-background-wiring";
import { HISTORY_SENT, WAIVERS_SENT, type SnapshotMessage } from "../src/extension/espn-league";

describe("ensureAlarm", () => {
  it("creates the alarm once, and never again while it exists (a worker that restarts all the time would never see it ring)", async () => {
    let existing: unknown;
    const create = vi.fn((name: string) => {
      existing = { name };
    });
    const alarms = { get: () => Promise.resolve(existing), create };
    expect(await ensureAlarm(alarms)).toBe(true);
    expect(await ensureAlarm(alarms)).toBe(false);
    expect(await ensureAlarm(alarms)).toBe(false);
    expect(create).toHaveBeenCalledTimes(1);
    expect(create).toHaveBeenCalledWith(BACKGROUND_ALARM, { periodInMinutes: WAKE_MINUTES });
  });
});

describe("onStorageChange", () => {
  it("forgets the leagues when the token is emptied (signing out), not for anything else", () => {
    const clear = vi.fn(() => Promise.resolve());
    expect(onStorageChange({ token: { newValue: "" } }, "local", { clear })).toBe(true);
    expect(onStorageChange({ token: {} }, "local", { clear })).toBe(true);
    expect(clear).toHaveBeenCalledTimes(2);
    expect(onStorageChange({ token: { newValue: "ots_x" } }, "local", { clear })).toBe(false);
    expect(onStorageChange({ serverUrl: { newValue: "" } }, "local", { clear })).toBe(false);
    expect(onStorageChange({ token: { newValue: "" } }, "session", { clear })).toBe(false);
    expect(clear).toHaveBeenCalledTimes(2);
  });
});

describe("onStorageChange: another key or server", () => {
  const DEFAULT = "https://ontheclock-production.up.railway.app";
  const run = (changes: Record<string, { oldValue?: unknown; newValue?: unknown }>) => {
    const clear = vi.fn(() => Promise.resolve());
    return { cleared: onStorageChange(changes, "local", { clear }), clear };
  };

  it("forgets the leagues when a different key or server replaces the old one", () => {
    expect(run({ token: { oldValue: "otc_a", newValue: "otc_b" } }).cleared).toBe(true);
    expect(run({ token: { oldValue: "ots_a", newValue: "otc_b" } }).cleared).toBe(true);
    expect(
      run({ serverUrl: { oldValue: "http://a.test", newValue: "http://b.test" } }).cleared,
    ).toBe(true);
    // an unset address is the default server: unset to another address is a change
    expect(run({ serverUrl: { newValue: "http://b.test" } }).cleared).toBe(true);
    expect(run({ serverUrl: { oldValue: "http://b.test", newValue: "" } }).cleared).toBe(true);
    expect(run({ serverUrl: { oldValue: "http://b.test" } }).cleared).toBe(true);
  });

  it("keeps them for a first sign-in, the same values saved again, and the default server", () => {
    expect(run({ token: { newValue: "otc_a" } }).cleared).toBe(false);
    expect(run({ token: { oldValue: "", newValue: "otc_a" } }).cleared).toBe(false);
    expect(run({ token: { oldValue: "otc_a", newValue: "otc_a" } }).cleared).toBe(false);
    expect(
      run({ serverUrl: { oldValue: "http://a.test", newValue: " http://a.test " } }).cleared,
    ).toBe(false);
    expect(run({ serverUrl: { newValue: DEFAULT } }).cleared).toBe(false);
    expect(run({ serverUrl: { oldValue: DEFAULT, newValue: "" } }).cleared).toBe(false);
    expect(run({ serverUrl: { oldValue: "", newValue: DEFAULT } }).cleared).toBe(false);
    expect(run({ signedInAs: { oldValue: "a@x.test", newValue: "b@x.test" } }).cleared).toBe(false);
  });

  it("only looks at the local area", () => {
    const clear = vi.fn(() => Promise.resolve());
    expect(onStorageChange({ token: { oldValue: "a", newValue: "b" } }, "sync", { clear })).toBe(
      false,
    );
    expect(clear).not.toHaveBeenCalled();
  });
});

describe("sameSignIn", () => {
  const used = { serverUrl: "http://a.test", token: "otc_a" };

  it("is true only while the saved server and key are the ones the send was made with", async () => {
    expect(await sameSignIn(used, () => Promise.resolve({ ...used }))).toBe(true);
    expect(await sameSignIn(used, () => Promise.resolve({ ...used, token: "otc_b" }))).toBe(false);
    expect(await sameSignIn(used, () => Promise.resolve({ ...used, token: "" }))).toBe(false);
    expect(
      await sameSignIn(used, () => Promise.resolve({ ...used, serverUrl: "http://b.test" })),
    ).toBe(false);
  });

  it("is false when the settings could not be read, then or now", async () => {
    expect(await sameSignIn(null, () => Promise.resolve(used))).toBe(false);
    expect(await sameSignIn(used, () => Promise.reject(new Error("storage gone")))).toBe(false);
  });
});

describe("rememberFromSend", () => {
  const waivers = (
    over: Partial<SnapshotMessage> = {},
    snapshot: object = { season: 2026, teamId: 3 },
  ) => ({ kind: "ontheclock-espn-waivers", leagueId: "55", snapshot, ...over }) as SnapshotMessage;
  const fakes = () => ({
    visited: vi.fn(() => Promise.resolve()),
    historySentFromTab: vi.fn(() => Promise.resolve()),
  });

  it("remembers a league only when the server took its waivers", async () => {
    const bg = fakes();
    await rememberFromSend(bg, waivers(), "waivers: the server answered 401");
    await rememberFromSend(bg, waivers(), "waivers: couldn't reach the server");
    expect(bg.visited).not.toHaveBeenCalled();
    await rememberFromSend(bg, waivers(), WAIVERS_SENT);
    expect(bg.visited).toHaveBeenCalledWith(
      { leagueId: "55", season: 2026, teamId: 3 },
      false,
      undefined,
    );
  });

  it("passes the guard on, so a send answered under another sign-in is not kept", async () => {
    const bg = fakes();
    const guard = () => Promise.resolve(true);
    await rememberFromSend(bg, waivers(), WAIVERS_SENT, guard);
    expect(bg.visited).toHaveBeenCalledWith(expect.anything(), false, guard);
    await rememberFromSend(
      bg,
      waivers({ route: "transactions" }, { season: 2026 }),
      HISTORY_SENT,
      guard,
    );
    expect(bg.historySentFromTab).toHaveBeenCalledWith("55", 2026, guard);
  });

  it("passes on whether it was a page's first send", async () => {
    const bg = fakes();
    await rememberFromSend(bg, waivers({ visit: true }), WAIVERS_SENT);
    expect(bg.visited).toHaveBeenCalledWith(expect.anything(), true, undefined);
  });

  it("ignores other routes and snapshots without a season or team", async () => {
    const bg = fakes();
    await rememberFromSend(bg, waivers({ route: "practice" }), WAIVERS_SENT);
    await rememberFromSend(bg, waivers({}, { season: 2026 }), WAIVERS_SENT);
    await rememberFromSend(bg, waivers({}, { teamId: 3 }), WAIVERS_SENT);
    expect(bg.visited).not.toHaveBeenCalled();
  });

  it("notes a history only when the server took it, with its season", async () => {
    const bg = fakes();
    const history = waivers({ route: "transactions" }, { season: 2026 });
    await rememberFromSend(bg, history, "history: the server answered 500");
    expect(bg.historySentFromTab).not.toHaveBeenCalled();
    await rememberFromSend(bg, history, HISTORY_SENT);
    expect(bg.historySentFromTab).toHaveBeenCalledWith("55", 2026, undefined);
    await rememberFromSend(bg, waivers({ route: "transactions" }, {}), HISTORY_SENT);
    expect(bg.historySentFromTab).toHaveBeenCalledTimes(1);
  });
});

describe("DraftPages and reloadBusy", () => {
  const none = () => Promise.resolve([]);
  const one = () => Promise.resolve([{}]);

  it("counts a page as drafting only while its draft goes on", () => {
    const pages = new DraftPages<string>();
    expect(pages.drafting).toBe(false);
    pages.add("live");
    pages.add("done");
    pages.over("done", true);
    expect(pages.drafting).toBe(true);
    pages.delete("live");
    expect(pages.drafting).toBe(false);
    expect(pages.size).toBe(1);
    // Retried: it goes on again.
    pages.over("done", false);
    expect(pages.drafting).toBe(true);
    pages.over("done", true);
    pages.delete("done");
    pages.over("gone", true);
    pages.add("gone");
    expect(pages.drafting).toBe(true);
  });

  it("a reload waits for a draft page and for a background read", async () => {
    const idle = { isBusy: () => Promise.resolve(false) };
    const reading = { isBusy: () => Promise.resolve(true) };
    expect(await reloadBusy(0, none, idle)).toBe(false);
    expect(await reloadBusy(1, none, idle)).toBe(true);
    expect(await reloadBusy(0, one, idle)).toBe(true);
    expect(await reloadBusy(0, none, reading)).toBe(true);
  });
});

describe("readInBackground", () => {
  const ESPN_LEAGUE = {
    id: 55,
    scoringPeriodId: 14,
    status: { finalScoringPeriod: 17 },
    settings: {
      rosterSettings: { lineupSlotCounts: { 0: 1, 2: 2, 20: 6 } },
      scheduleSettings: { matchupPeriodCount: 14, playoffTeamCount: 6 },
    },
    teams: [{ id: 3, owners: ["{0A1B2C3D-0000-4000-8000-ABCDEFABCDEF}"], roster: { entries: [] } }],
  };

  it("reads the remembered team without any cookie and ends in sent (the team is passed to the reader)", async () => {
    const posted: string[] = [];
    const wiring = {
      server: () => Promise.resolve({ ok: true as const, url: "http://x.test", token: "t" }),
      progress: () => Promise.resolve(),
      espnFetch: (url: string) =>
        Promise.resolve({
          ok: true,
          status: 200,
          json: () => Promise.resolve(url.includes("kona") ? { players: [] } : ESPN_LEAGUE),
        }),
      post: (url: string) => {
        posted.push(url);
        return Promise.resolve({ status: 200 });
      },
    };
    const league = {
      leagueId: "55",
      season: 2026,
      teamId: 3,
      lastSentAt: 0,
      lastHistoryAt: null,
      problem: null,
    };
    const report = await readInBackground(wiring, league, false);
    expect(report.kind).toBe("sent");
    expect(posted.some((url) => url.endsWith("/leagues/55/waivers"))).toBe(true);
    // a team that isn't in the league is reported, not read as someone else's
    expect((await readInBackground(wiring, { ...league, teamId: 9 }, false)).kind).toBe(
      "team-gone",
    );
  });

  it("marks progress before every request to ESPN, with the login but no cookie of its own", async () => {
    const events: string[] = [];
    const wiring = {
      server: () => Promise.resolve({ ok: true as const, url: "http://x.test", token: "t" }),
      progress: () => {
        events.push("progress");
        return Promise.resolve();
      },
      espnFetch: (url: string, init: { credentials: string }) => {
        events.push(`fetch ${init.credentials} ${url.includes("kona") ? "players" : "league"}`);
        return Promise.resolve({ ok: false, status: 401, json: () => Promise.resolve({}) });
      },
      post: () => Promise.resolve({ status: 200 }),
    };
    const report = await readInBackground(
      wiring,
      {
        leagueId: "55",
        season: 2026,
        teamId: 3,
        lastSentAt: 0,
        lastHistoryAt: null,
        problem: null,
      },
      false,
    );
    expect(report.kind).toBe("auth");
    expect(events).toEqual(["progress", "fetch include league"]);
  });

  it("says why when the server can't be reached for sending", async () => {
    const wiring = {
      server: () => Promise.resolve({ ok: false as const, problem: "Sign in first." }),
      progress: () => Promise.resolve(),
      espnFetch: () => Promise.resolve({ ok: false, status: 500, json: () => Promise.resolve({}) }),
      post: () => Promise.resolve({ status: 200 }),
    };
    const report = await readInBackground(
      wiring,
      {
        leagueId: "55",
        season: 2026,
        teamId: 3,
        lastSentAt: 0,
        lastHistoryAt: null,
        problem: null,
      },
      true,
    );
    expect(report.kind).toBe("failed");
  });
});
