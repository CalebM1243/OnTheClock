// Finished draft prep follows the account (#2979).
import { describe, expect, it, vi } from "vitest";

import { readDraftReadings } from "../src/site/draft-reading";
import { readyFor } from "../src/site/GetReady";
import { DEFAULT_SETUP, type LeagueSetup } from "../src/site/league-setup";
import { readPrepDone, sendPrepDone } from "../src/site/prep-done";
import {
  EMPTY,
  rememberPracticeDone,
  rememberPracticeStart,
  type Printed,
  type ReadyStore,
} from "../src/site/ready";

const SERVER = "https://otc.example";
const LEAGUE = "sleeper:1180000000000000001";
const NOW = Date.UTC(2027, 7, 20, 18);
const DAY = 86_400_000;

const SHEET: Printed = {
  at: NOW - DAY,
  spot: 3,
  teams: 12,
  scoring: "ppr",
  dateMs: null,
  auction: false,
  lineup: "1qb",
};

const answer = (status: number, body: unknown) => ({
  status,
  headers: { get: () => null },
  json: () => Promise.resolve(body),
});

const setup: LeagueSetup = {
  ...DEFAULT_SETUP,
  settingsRead: true,
  scoringChecked: true,
  slot: 3,
  teams: 12,
  scoring: "ppr",
  source: { kind: "sleeper", id: "1180000000000000001" },
};

function texts(ready: ReadyStore, done?: Parameters<typeof readyFor>[0]["readings"]): string {
  const list = readyFor({ setup, ready, readings: done, now: NOW });
  return (list?.items ?? []).map((item) => item.text).join("\n");
}

describe("what was done on another device", () => {
  it("is ticked here", () => {
    const got = texts(EMPTY, {
      done: { league: LEAGUE, practicedAt: NOW - DAY, printed: SHEET },
    });
    expect(got).toContain("Practice draft finished yesterday");
    expect(got).toContain("Cheat sheet printed yesterday");
  });

  it("says what changed since it was printed", () => {
    const got = texts(EMPTY, { done: { league: LEAGUE, printed: { ...SHEET, spot: 9 } } });
    expect(got).toContain("draft spot was 9, now 3");
  });

  it("gives way to a newer mark of this browser's", () => {
    const here: ReadyStore = {
      ...EMPTY,
      practiced: { [LEAGUE]: NOW },
      printed: { [LEAGUE]: { ...SHEET, at: NOW } },
    };
    const got = texts(here, {
      done: { league: LEAGUE, practicedAt: NOW - 9 * DAY, printed: { ...SHEET, spot: 9 } },
    });
    expect(got).toContain("Practice draft finished today");
    expect(got).toContain("Cheat sheet printed today");
  });

  it("is not another league's", () => {
    const got = texts(EMPTY, { done: { league: "sleeper:2", practicedAt: NOW } });
    expect(got).toContain("No finished practice draft yet");
  });

  it("expires after 60 days like this browser's marks", () => {
    const got = texts(EMPTY, { done: { league: LEAGUE, practicedAt: NOW - 61 * DAY } });
    expect(got).toContain("No finished practice draft yet");
  });
});

describe("the two requests", () => {
  it("reads with the league's other readings, and leaves nonsense out", async () => {
    const fetch = vi.fn((url: string) =>
      Promise.resolve(
        url.includes("/prep-done/")
          ? answer(200, { practicedAt: NOW, printed: { at: "soon" } })
          : answer(404, null),
      ),
    );
    const got = await readDraftReadings(fetch, SERVER, "k", LEAGUE);
    expect(got?.done).toMatchObject({ league: LEAGUE, practicedAt: NOW });
    // A sheet that makes no sense is left out of the list.
    expect(texts(EMPTY, got)).toContain("Cheat sheet not printed yet");
    expect(fetch.mock.calls.map(([url]) => url)).toContain(
      `${SERVER}/api/v1/prep-done/sleeper%3A1180000000000000001`,
    );
  });

  it("says nothing when there is nothing, or no server", async () => {
    const none = () => Promise.resolve(answer(200, { practicedAt: null, printed: null }));
    expect(await readPrepDone(none, SERVER, "k", LEAGUE)).toBeUndefined();
    const down = () => Promise.reject(new Error("offline"));
    expect(await readPrepDone(down, SERVER, "k", LEAGUE)).toBeUndefined();
  });

  it("sends what was just done, and a failure is left alone", () => {
    const fetch = vi.fn(() => Promise.reject(new Error("offline")));
    sendPrepDone(fetch, SERVER, "k", LEAGUE, { practicedAt: NOW });
    expect(fetch).toHaveBeenCalledWith(
      `${SERVER}/api/v1/prep-done/sleeper%3A1180000000000000001`,
      expect.objectContaining({ method: "PUT", body: JSON.stringify({ practicedAt: NOW }) }),
    );
  });

  it("is told of a finished practice draft once", () => {
    const data = new Map<string, string>();
    const store = {
      getItem: (key: string) => data.get(key) ?? null,
      setItem: (key: string, value: string) => void data.set(key, value),
    };
    const draft = `practice-${"a".repeat(32)}`;
    rememberPracticeStart(store, draft, LEAGUE);
    expect(rememberPracticeDone(store, draft, NOW)).toBe(LEAGUE);
    expect(rememberPracticeDone(store, draft, NOW)).toBeUndefined();
  });
});
