/** Edges of the extension's worker side of the ESPN feed (`extension/espn-relay.ts`). */
import { describe, expect, it } from "vitest";

import {
  BATCH,
  FLUSH_DELAY_MS,
  MAX_LINES,
  MIN_BATCH_GAP_MS,
  EspnRelay,
  type CapturePort,
  type Reply,
} from "../src/extension/espn-relay";
import { FakeTimers, settle } from "./helpers";

const FEED = `espn-${"0a".repeat(16)}`;
const START = {
  kind: "espnStart",
  room: { leagueId: "77", season: "2027", teamId: 4 },
  league: { id: 77 },
  players: [{ id: 1 }],
  history: [],
};

interface Call {
  url: string;
  lines: string[];
  signal: AbortSignal;
  answer(status: number, json: () => Promise<unknown>): void;
}

const given = (body: unknown) => () => Promise.resolve(body);
const STARTED = given({ feedId: FEED, writeKey: "k".repeat(43), context: { managers: [] } });

async function feed() {
  const timers = new FakeTimers();
  const calls: Call[] = [];
  const relay = new EspnRelay({
    loadSettings: () =>
      Promise.resolve({ serverUrl: "https://otc.example.test", token: "t".repeat(40) }),
    fetch: (url, init) =>
      new Promise<Reply>((resolve, reject) => {
        calls.push({
          url,
          lines: (JSON.parse(init.body) as { lines?: string[] }).lines ?? [],
          signal: init.signal,
          answer: (status, json) => resolve({ status, headers: { get: () => null }, json }),
        });
        init.signal.addEventListener("abort", () => reject(new Error("aborted")));
      }),
    timers,
  });
  const port: CapturePort = { postMessage: () => undefined, disconnect: () => undefined };
  relay.connected(port);
  relay.received(port, START);
  await settle();
  const last = (): Call => {
    const call = calls.at(-1);
    if (call === undefined) throw new Error("no request yet");
    return call;
  };
  const tick = async (ms: number) => {
    timers.advance(ms);
    await settle();
  };
  /** The page hears lines `from` up to (not including) `to`. */
  const hear = (from: number, to: number) => {
    for (let at = from; at < to; at += BATCH) {
      const lines = Array.from({ length: Math.min(BATCH, to - at) }, (_, i) => `L ${at + i}`);
      relay.received(port, { kind: "espnLines", lines });
    }
  };
  return { relay, port, last, tick, hear };
}

describe("the ESPN relay's edges", () => {
  it("skips no unsent line when sent ones are dropped", async () => {
    const { last, tick, hear } = await feed();
    last().answer(201, STARTED);
    await settle();
    hear(0, BATCH);
    await tick(FLUSH_DELAY_MS + MIN_BATCH_GAP_MS);
    expect(last().lines[0]).toBe("L 0");
    last().answer(200, given({}));
    await settle();
    hear(BATCH, MAX_LINES + BATCH); // pushes out the lines already sent
    await tick(FLUSH_DELAY_MS + MIN_BATCH_GAP_MS);
    expect(last().lines[0]).toBe(`L ${BATCH}`);
  });

  it("starts at the oldest kept line when more are dropped than were sent", async () => {
    const { last, tick, hear } = await feed();
    last().answer(201, STARTED);
    await settle();
    hear(0, BATCH);
    await tick(FLUSH_DELAY_MS + MIN_BATCH_GAP_MS);
    last().answer(200, given({}));
    await settle();
    hear(BATCH, MAX_LINES + 2 * BATCH); // pushes out the sent lines and as many unsent
    await tick(FLUSH_DELAY_MS + MIN_BATCH_GAP_MS);
    expect(last().lines).toHaveLength(BATCH);
    expect(last().lines[0]).toBe(`L ${2 * BATCH}`);
  });

  it("does not wait for the body of a goodbye's answer", async () => {
    const { relay, port, last, tick } = await feed();
    last().answer(201, STARTED);
    await settle();
    relay.disconnected(port);
    await settle();
    expect(last().url).toContain(`/feeds/${FEED}/goodbye`);
    last().answer(200, () => new Promise(() => undefined));
    await settle();
    await tick(120_000);
    expect(last().signal.aborted).toBe(false);
  });
});
