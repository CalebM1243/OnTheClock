/** Edges of the extension's ESPN reader in the draft room (`extension/espn-capture.ts`). */
import { describe, expect, it } from "vitest";

import {
  EspnCapture,
  LEAGUE_RETRY_MS,
  REREAD_EVERY_MS,
  type CapturePortLike,
} from "../src/extension/espn-capture";
import { FakeTimers, settle } from "./helpers";

const PAGE = "https://fantasy.espn.com/football/draft?leagueId=77&seasonId=2027&teamId=4";

interface Answer {
  status: number;
  retryAfter?: string;
}

/** A draft room whose league and player list answer as told (200: a small good answer). */
function room(league: Answer, players: Answer = { status: 200 }) {
  const timers = new FakeTimers();
  const reads: string[] = [];
  let hear: (message: unknown) => void = () => undefined;
  const port: CapturePortLike = {
    postMessage: () => undefined,
    disconnect: () => undefined,
    onMessage: (listener) => (hear = listener),
    onDisconnect: () => undefined,
  };
  const capture = new EspnCapture({
    window: {
      location: { href: PAGE, origin: "https://fantasy.espn.com" },
      addEventListener: () => undefined,
      postMessage: () => undefined,
    },
    fetch: (url) => {
      const isPlayers = url.includes("/players") && !url.includes("/leaguedefaults/");
      const isLeague = url.includes("/leagues/");
      reads.push(isPlayers ? "players" : isLeague ? "league" : "other");
      const answer = isPlayers ? players : isLeague ? league : { status: 200 };
      const body = isPlayers
        ? [{ id: 1, fullName: "Made Up", defaultPositionId: 2, proTeamId: 3 }]
        : { id: 77, seasonId: 2027, members: [], teams: [] };
      return Promise.resolve({
        ok: answer.status === 200,
        status: answer.status,
        headers: {
          get: (name: string) => (name === "Retry-After" ? (answer.retryAfter ?? null) : null),
        },
        json: () => Promise.resolve(body),
      });
    },
    connect: () => port,
    setTimeout: (callback, ms) => timers.set(callback, ms),
    clearTimeout: (handle) => timers.clear(handle),
    now: () => timers.time,
  });
  const count = (kind: string) => reads.filter((read) => read === kind).length;
  const tick = async (ms: number) => {
    timers.advance(ms);
    await settle();
  };
  const begin = async () => {
    capture.begin();
    await settle();
  };
  return { capture, timers, count, tick, begin, hear: (message: unknown) => hear(message) };
}

describe("the draft room reader's edges", () => {
  it.each(["99999", "30s", "wait 9999"])(
    "waits its own time when ESPN asks for %j, which is no number of seconds",
    async (retryAfter) => {
      const { begin, count, tick } = room({ status: 500, retryAfter });
      await begin();
      expect(count("league")).toBe(1);
      await tick(LEAGUE_RETRY_MS[0]);
      expect(count("league")).toBe(2);
    },
  );

  it.each([401, 403, 404])("asks for the player list once when ESPN answers %i", async (status) => {
    const { begin, count } = room({ status: 200 }, { status });
    await begin();
    expect(count("players")).toBe(1);
  });

  it("leaves no timer running after the page closes", async () => {
    const { capture, timers, begin } = room({ status: 200 }, { status: 500 });
    await begin();
    expect(timers.waiting).toBeGreaterThan(0); // the player list is to be read again
    capture.stop();
    expect(timers.waiting).toBe(0);
  });

  it("ignores a refusal that arrives before it has started anything", async () => {
    const { begin, hear, capture, tick } = room({ status: 500 });
    await begin();
    expect(() => hear({ kind: "espnRefused" })).not.toThrow();
    await tick(REREAD_EVERY_MS);
    expect(capture.notice).toBeNull();
  });
});
