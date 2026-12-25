import { describe, expect, it } from "vitest";

import type { YahooRoomConfig } from "../src/core/yahoo";
import type { CapturePortLike, CaptureWindow } from "../src/extension/espn-capture";
import type { CaptureToWorker } from "../src/extension/espn-relay";
import { BETA_NOTE, BLOCKED_MS, YahooCapture } from "../src/extension/yahoo-capture";
import { YAHOO_TAP_BACKLOG, YAHOO_TAP_LINES } from "../src/extension/yahoo-tap";
import { FakeTimers, settle } from "./helpers";

const CONFIG: YahooRoomConfig = {
  pageHosts: ["draft.example.test"],
  room: { path: /^\/room\/?$/, leagueKey: "league", seasonKey: "season", teamKey: "team" },
  socketHosts: ["socket.example.test"],
  reads: {
    league: "https://api.example.test/league/{league}/{season}",
    players: "https://api.example.test/players/{season}",
  },
};
const PAGE = "https://draft.example.test/room?league=77&season=2027&team=4";
const ORIGIN = "https://draft.example.test";
const FEED = `yahoo-${"0a".repeat(16)}`;
const LEAGUE = { name: "L", num_teams: 12, teams: [{ team_id: 1, name: "T", email: "x@y.test" }] };
const PLAYERS = [{ id: 1, name: "A B", position: "RB", team: "DET", rank: 1 }];

class Port implements CapturePortLike {
  readonly said: CaptureToWorker[] = [];
  private messageListener: ((message: unknown) => void) | null = null;
  postMessage(message: CaptureToWorker): void {
    this.said.push(message);
  }
  disconnect(): void {}
  onMessage(listener: (message: unknown) => void): void {
    this.messageListener = listener;
  }
  onDisconnect(): void {}
  send(message: unknown): void {
    this.messageListener?.(message);
  }
  lines(): string[] {
    return this.said.flatMap((m) => (m.kind === "espnLines" ? [...m.lines] : []));
  }
}

class Win implements CaptureWindow {
  readonly location = { href: PAGE, origin: ORIGIN };
  readonly posted: unknown[] = [];
  readonly listeners: ((event: MessageEvent) => void)[] = [];
  addEventListener(_type: "message", listener: (event: MessageEvent) => void): void {
    this.listeners.push(listener);
  }
  postMessage(message: unknown): void {
    this.posted.push(message);
  }
  tap(lines: string[]): void {
    for (const l of this.listeners)
      l({ data: { kind: YAHOO_TAP_LINES, lines }, source: this } as unknown as MessageEvent);
  }
}

class Rig {
  readonly timers = new FakeTimers();
  readonly win = new Win();
  readonly port = new Port();
  readonly reads: string[] = [];
  status = 200;
  statusFor: ((url: string) => number) | null = null;
  clock = 0;
  readonly capture: YahooCapture;

  constructor(href = PAGE, config: YahooRoomConfig = CONFIG) {
    this.win.location.href = href;
    this.capture = new YahooCapture({
      window: this.win,
      fetch: (url) => {
        this.reads.push(url);
        const status = this.statusFor?.(url) ?? this.status;
        const body = url.includes("/players/") ? PLAYERS : LEAGUE;
        return Promise.resolve({ ok: status === 200, status, json: () => Promise.resolve(body) });
      },
      connect: () => this.port,
      setTimeout: (callback, ms) => this.timers.set(callback, ms),
      clearTimeout: (handle) => this.timers.clear(handle),
      now: () => this.clock,
      config,
    });
  }

  async open(): Promise<void> {
    this.capture.begin();
    await settle();
  }
}

describe("YahooCapture", () => {
  it("does nothing while the room is not configured", async () => {
    const rig = new Rig(PAGE, { pageHosts: [], room: null, socketHosts: [], reads: null });
    expect(rig.capture.room).toBeNull();
    await rig.open();
    expect(rig.reads).toEqual([]);
    expect(rig.win.posted).toEqual([]);
  });

  it("reads each address once, cut down, and starts the feed with it", async () => {
    const rig = new Rig();
    await rig.open();
    expect(rig.reads).toEqual([
      "https://api.example.test/league/77/2027",
      "https://api.example.test/players/2027",
    ]);
    expect(rig.win.posted).toEqual([{ kind: YAHOO_TAP_BACKLOG }]);
    const start = rig.port.said.find((m) => m.kind === "espnStart");
    expect(start).toMatchObject({ room: { leagueId: "77", season: "2027", teamId: 4 } });
    expect(JSON.stringify(start)).not.toContain("x@y.test");
    expect(rig.capture.notice).toBe(BETA_NOTE);
  });

  it("passes on the lines the tap heard, cut again, in order", async () => {
    const rig = new Rig();
    await rig.open();
    rig.win.tap(["R|1|2", "E|chat", "0|1|9|1|BN|0|extra"]);
    rig.timers.advance(300);
    await settle();
    expect(rig.port.lines()).toEqual(["R|1|2", "0|1|9|1|BN|0"]);
  });

  it("reads the league once more when the order is first set, and the players never again", async () => {
    const rig = new Rig();
    await rig.open();
    rig.win.tap(["R|1|2"]);
    await settle();
    expect(rig.reads.filter((u) => u.includes("/league/"))).toHaveLength(2);
    expect(rig.reads.filter((u) => u.includes("/players/"))).toHaveLength(1);
    rig.win.tap(["R|1|2", "R|2|1"]);
    await settle();
    expect(rig.reads).toHaveLength(3);
  });

  it("asks for nothing for two minutes after a 999 and tells the person once", async () => {
    const rig = new Rig();
    rig.status = 999;
    await rig.open();
    expect(rig.reads).toHaveLength(1); // the league was asked; the players were not
    expect(rig.capture.problem?.detail).toMatch(/slow down/);
    const before = rig.capture.problem;
    rig.status = 200;
    rig.clock = BLOCKED_MS - 1;
    rig.win.tap(["R|1|2"]); // the order is set: a read is due, but Yahoo is being left alone
    await settle();
    expect(rig.reads).toHaveLength(1);
    expect(rig.capture.problem).toBe(before);
    rig.clock = BLOCKED_MS + 1;
    rig.win.tap(["R|1|2", "R|2|1"]);
    await settle();
    expect(rig.capture.problem).toBe(before);
  });

  it("tries once more when the block ends with no feed started, and only once", async () => {
    const rig = new Rig();
    rig.status = 999;
    await rig.open();
    expect(rig.capture.problem?.detail).toMatch(/tries once more/);
    expect(rig.reads).toHaveLength(1);
    rig.status = 200;
    rig.clock = BLOCKED_MS + 2_000;
    rig.timers.advance(BLOCKED_MS + 2_000);
    await settle();
    expect(rig.reads.length).toBe(3); // the league and the players, once each
    expect(rig.port.said.some((m) => m.kind === "espnStart")).toBe(true);
    rig.timers.advance(10 * BLOCKED_MS);
    await settle();
    expect(rig.reads.length).toBe(3);
  });

  it("tries once more when the 999 comes on the players read", async () => {
    const rig = new Rig();
    rig.statusFor = (url) => (url.includes("/players/") ? 999 : 200);
    await rig.open();
    expect(rig.reads).toHaveLength(2);
    expect(rig.port.said.some((m) => m.kind === "espnStart")).toBe(false);
    rig.statusFor = null;
    rig.clock = BLOCKED_MS + 2_000;
    rig.timers.advance(BLOCKED_MS + 2_000);
    await settle();
    expect(rig.port.said.some((m) => m.kind === "espnStart")).toBe(true);
    const count = rig.reads.length;
    rig.timers.advance(10 * BLOCKED_MS);
    await settle();
    expect(rig.reads.length).toBe(count);
  });

  it("does not retry a second time when the retry is blocked again", async () => {
    const rig = new Rig();
    rig.status = 999;
    await rig.open();
    rig.clock = BLOCKED_MS + 2_000;
    rig.timers.advance(BLOCKED_MS + 2_000);
    await settle();
    expect(rig.reads).toHaveLength(2);
    rig.timers.advance(20 * BLOCKED_MS);
    await settle();
    expect(rig.reads).toHaveLength(2);
  });

  it("keeps one read in flight when the order arrives during the first read", async () => {
    const rig = new Rig();
    rig.capture.begin();
    rig.win.tap(["R|1|2"]); // before the first read has answered
    await settle();
    expect(rig.reads.filter((u) => u.includes("/league/"))).toHaveLength(1);
    expect(rig.reads.filter((u) => u.includes("/players/"))).toHaveLength(1);
  });

  it("is never asked more than the issue allows, whatever the room says", async () => {
    const rig = new Rig();
    await rig.open();
    for (let i = 0; i < 50; i += 1) {
      rig.win.tap([`R|${i}|2`, "C|30", `0|${i + 1}|1|1|BN|0`]);
      rig.timers.advance(10_000);
      await settle();
    }
    expect(rig.reads.length).toBeLessThanOrEqual(3);
  });

  it("says so when the league cannot be read, and does not ask again by itself", async () => {
    const rig = new Rig();
    rig.status = 500;
    await rig.open();
    expect(rig.capture.problem?.detail).toMatch(/could not read/);
    rig.timers.advance(10 * 60_000);
    await settle();
    expect(rig.reads).toHaveLength(2);
  });

  it("takes the worker's feed and problems", async () => {
    const rig = new Rig();
    await rig.open();
    rig.port.send({ kind: "espnFeed", feedId: FEED, slot: 3 });
    expect(rig.capture.feedId).toBe(FEED);
    expect(rig.capture.slot).toBe(3);
    rig.port.send({ kind: "espnProblem", detail: "no server", fatal: true });
    expect(rig.capture.problem).toEqual({ detail: "no server", fatal: true });
  });
});
