import { describe, expect, it } from "vitest";

import {
  EspnRelay,
  readCaptureMessage,
  type CapturePort,
  type Reply,
  type WorkerToCapture,
} from "../src/extension/espn-relay";
import { YAHOO_PLATFORM } from "../src/extension/yahoo-platform";
import { FakeTimers, settle } from "./helpers";

const FEED = `yahoo-${"0a".repeat(16)}`;
const KEY = "k".repeat(43);
const START = {
  kind: "espnStart",
  room: { leagueId: "77", season: "2027", teamId: 4 },
  league: { num_teams: 12 },
  players: [{ id: 1 }],
};

class Port implements CapturePort {
  readonly told: WorkerToCapture[] = [];
  postMessage(message: WorkerToCapture): void {
    this.told.push(message);
  }
  disconnect(): void {}
}

interface Call {
  url: string;
  body: Record<string, unknown>;
  answer(status: number, body?: unknown): void;
}

function rig() {
  const timers = new FakeTimers();
  const calls: Call[] = [];
  const relay = new EspnRelay({
    platform: YAHOO_PLATFORM,
    loadSettings: () =>
      Promise.resolve({ serverUrl: "https://otc.example.test", token: "t".repeat(40) }),
    fetch: (url, init) =>
      new Promise<Reply>((resolve) => {
        calls.push({
          url,
          body: JSON.parse(init.body) as Record<string, unknown>,
          answer: (status, body) =>
            resolve({
              status,
              headers: { get: () => null },
              json: () => Promise.resolve(body),
            }),
        });
      }),
    timers,
  });
  return { relay, calls, timers };
}

describe("the relay serving Yahoo", () => {
  it("starts a feed on Yahoo's path, sends its lines there, and says goodbye there", async () => {
    const { relay, calls, timers } = rig();
    const port = new Port();
    relay.connected(port);
    relay.received(port, START);
    await settle();
    expect(calls[0]?.url).toBe("https://otc.example.test/api/v1/yahoo/feeds");
    expect(calls[0]?.body).toMatchObject({ leagueId: "77", season: "2027", teamId: 4 });
    calls[0]?.answer(201, {
      feedId: FEED,
      writeKey: KEY,
      context: { managers: [{ platformId: "4", draftSlot: 2 }] },
    });
    await settle();
    expect(port.told.at(-1)).toEqual({ kind: "espnFeed", feedId: FEED, slot: 2 });
    relay.received(port, { kind: "espnLines", lines: ["R|4|1", "0|1|9|4|BN|0"] });
    timers.advance(1_000);
    await settle();
    expect(calls[1]?.url).toBe(`https://otc.example.test/api/v1/yahoo/feeds/${FEED}/frames`);
    expect(calls[1]?.body).toEqual({ writeKey: KEY, lines: ["R|4|1", "0|1|9|4|BN|0"] });
    calls[1]?.answer(200, { lines: 2 });
    await settle();
    relay.disconnected(port);
    await settle();
    expect(calls.at(-1)?.url).toBe(`https://otc.example.test/api/v1/yahoo/feeds/${FEED}/goodbye`);
  });

  it("does not take an ESPN feed id for a Yahoo feed", async () => {
    const { relay, calls } = rig();
    const port = new Port();
    relay.connected(port);
    relay.received(port, START);
    await settle();
    calls[0]?.answer(201, { feedId: `espn-${"0a".repeat(16)}`, writeKey: KEY });
    await settle();
    expect(port.told.some((m) => m.kind === "espnFeed")).toBe(false);
  });

  it("checks messages against Yahoo's limits", () => {
    expect(readCaptureMessage(START, YAHOO_PLATFORM)).not.toBeNull();
    expect(
      readCaptureMessage(
        { ...START, room: { ...START.room, leagueId: "nfl.l.1" } },
        YAHOO_PLATFORM,
      ),
    ).toBeNull();
    expect(
      readCaptureMessage(
        { kind: "espnLines", lines: ["R|" + "1|".repeat(200_000)] },
        YAHOO_PLATFORM,
      ),
    ).toBeNull();
    expect(
      readCaptureMessage({ kind: "espnLines", lines: ["R|1|2"] }, YAHOO_PLATFORM),
    ).not.toBeNull();
  });
});

describe("a Yahoo feed id in the panel's own code", () => {
  const id = `yahoo-${"0a".repeat(16)}`;
  it("is followable, with its own channel and presence routes", async () => {
    const { channelUrl, isFollowable } = await import("../src/core/channel");
    const { presencePath } = await import("../src/core/presence");
    expect(isFollowable(id)).toBe(true);
    expect(isFollowable("yahoo-xyz")).toBe(false);
    expect(channelUrl("https://server.test", id)).toBe(
      `wss://server.test/api/v1/yahoo/feeds/${id}/channel`,
    );
    expect(presencePath(id, 3)).toBe(`/api/v1/yahoo/feeds/${id}/presence?slot=3`);
  });
});
