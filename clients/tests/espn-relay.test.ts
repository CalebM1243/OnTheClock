import { describe, expect, it } from "vitest";

import {
  BATCH,
  FLUSH_DELAY_MS,
  MIN_BATCH_GAP_MS,
  HEARTBEAT_MS,
  MAX_LINES,
  EspnRelay,
  readCaptureMessage,
  type CapturePort,
  type Reply,
  type WorkerToCapture,
} from "../src/extension/espn-relay";
import type { ServerSettings } from "../src/extension/settings";
import { FakeTimers, settle } from "./helpers";

const FEED = `espn-${"0a".repeat(16)}`;
const FEED_2 = `espn-${"0b".repeat(16)}`;
const KEY = "k".repeat(43);
const ROOM = { leagueId: "77", season: "2027", teamId: 4 };
const PAST = { season: "2026", league: { id: 77 }, players: [] };
const START = {
  kind: "espnStart",
  room: ROOM,
  league: { id: 77 },
  players: [{ id: 1 }],
  history: [PAST],
};

class Port implements CapturePort {
  readonly told: WorkerToCapture[] = [];
  closed = false;
  breaks = false;
  postMessage(message: WorkerToCapture): void {
    if (this.breaks) throw new Error("gone");
    this.told.push(message);
  }
  disconnect(): void {
    this.closed = true;
  }
  get last(): WorkerToCapture | undefined {
    return this.told.at(-1);
  }
}

interface Call {
  url: string;
  body: Record<string, unknown>;
  headers: Record<string, string>;
  signal: AbortSignal;
  answer(status: number, body?: unknown, headers?: Record<string, string>): void;
  /** Answer with headers now and the body when the returned function is called (never,
   * if it isn't). */
  answerSlowly(status: number, headers?: Record<string, string>): (body: unknown) => void;
  fail(): void;
}

function reply(status: number, body: unknown, headers: Record<string, string>): Reply {
  return {
    status,
    headers: { get: (name) => headers[name] ?? null },
    json: () => (body === undefined ? Promise.reject(new Error("no body")) : Promise.resolve(body)),
  };
}

function started(feedId = FEED, slot = 3): unknown {
  return {
    feedId,
    writeKey: KEY,
    context: {
      managers: [
        { platformId: "1", draftSlot: 1 },
        { platformId: "4", draftSlot: slot },
      ],
    },
  };
}

class Rig {
  readonly timers = new FakeTimers();
  readonly calls: Call[] = [];
  settings: ServerSettings = { serverUrl: "https://otc.example.test", token: "t".repeat(40) };
  settingsFail = false;
  readonly logs: string[] = [];
  readonly over: boolean[] = [];
  /** The league to keep, as each of those came with it. */
  readonly rooms: (string | null)[] = [];
  readonly relay: EspnRelay;

  constructor(
    options: { maxFailures?: number; maxRestarts?: number; giveUpSeconds?: number } = {},
  ) {
    this.relay = new EspnRelay({
      loadSettings: () =>
        this.settingsFail ? Promise.reject(new Error("no")) : Promise.resolve(this.settings),
      fetch: (url, init) =>
        new Promise<Reply>((resolve, reject) => {
          const call: Call = {
            url,
            body: JSON.parse(init.body) as Record<string, unknown>,
            headers: init.headers,
            signal: init.signal,
            answer: (status, body, headers = {}) => resolve(reply(status, body, headers)),
            answerSlowly: (status, headers = {}) => {
              let give: (body: unknown) => void = () => undefined;
              const later = new Promise<unknown>((done) => {
                give = done;
              });
              resolve({
                status,
                headers: { get: (name) => headers[name] ?? null },
                json: () => later,
              });
              return give;
            },
            fail: () => reject(new Error("network")),
          };
          init.signal.addEventListener("abort", () => reject(new Error("aborted")));
          this.calls.push(call);
        }),
      timers: this.timers,
      log: (text) => this.logs.push(text),
      over: (_port, over, room) => {
        this.over.push(over);
        this.rooms.push(room?.leagueId ?? null);
      },
      ...options,
    });
  }

  get call(): Call {
    const call = this.calls.at(-1);
    if (call === undefined) throw new Error("no request yet");
    return call;
  }

  async page(start: object = START): Promise<Port> {
    const port = new Port();
    this.relay.connected(port);
    this.relay.received(port, start);
    await settle();
    return port;
  }

  async startFeed(port: Port, feedId = FEED): Promise<void> {
    this.call.answer(201, started(feedId));
    await settle();
    expect(port.last).toEqual({ kind: "espnFeed", feedId, slot: 3 });
  }

  lines(port: Port, lines: string[]): void {
    this.relay.received(port, { kind: "espnLines", lines });
  }

  async tick(ms: number): Promise<void> {
    this.timers.advance(ms);
    await settle();
  }
}

describe("readCaptureMessage", () => {
  it("accepts the three messages", () => {
    expect(readCaptureMessage({ kind: "ping" })).toEqual({ kind: "ping" });
    expect(readCaptureMessage({ kind: "espnLines", lines: ["A"] })).toEqual({
      kind: "espnLines",
      lines: ["A"],
    });
    expect(readCaptureMessage(START)).toEqual(START);
    expect(readCaptureMessage({ ...START, room: { ...ROOM, teamId: null } })).not.toBeNull();
    // An older page script sends no history: still a start, with none.
    const { history: _none, ...old } = START;
    expect(readCaptureMessage(old)).toEqual({ ...START, history: [] });
  });

  it.each([
    null,
    "ping",
    { kind: "other" },
    { kind: "espnLines", lines: "A" },
    { kind: "espnLines", lines: [1] },
    { kind: "espnLines", lines: Array.from({ length: BATCH + 1 }, () => "A") },
    { kind: "espnLines", lines: ["A".repeat(300_000)] },
    { ...START, room: null },
    { ...START, room: { ...ROOM, leagueId: "x" } },
    { ...START, room: { ...ROOM, leagueId: 77 } },
    { ...START, room: { ...ROOM, season: "27" } },
    { ...START, room: { ...ROOM, teamId: 0 } },
    { ...START, room: { ...ROOM, teamId: "4" } },
    { ...START, league: [] },
    { ...START, league: null },
    { ...START, players: {} },
    { ...START, players: Array.from({ length: 6001 }, () => ({})) },
    { ...START, history: {} },
    { ...START, history: [null] },
    { ...START, history: [[]] },
    { ...START, history: Array.from({ length: 6 }, () => PAST) },
  ])("refuses %j", (message) => {
    expect(readCaptureMessage(message)).toBeNull();
  });
});

describe("EspnRelay", () => {
  it("sends every kept line once to the feed a fuller start makes", async () => {
    const rig = new Rig();
    const port = await rig.page();
    await rig.startFeed(port);
    rig.lines(port, ["SELECTED 1 2 3", "SELECTED 2 3 4"]);
    await rig.tick(FLUSH_DELAY_MS);
    rig.call.answer(200);
    await settle();
    rig.lines(port, ["SELECTED 3 4 5"]);
    await rig.tick(FLUSH_DELAY_MS);
    const stale = rig.call; // still unanswered when the fuller start arrives

    rig.relay.received(port, { ...START, players: [{ id: 1 }, { id: 2 }] });
    await settle();
    await rig.startFeed(port, FEED_2);
    stale.answer(404);
    await rig.tick(FLUSH_DELAY_MS * 2);
    expect(rig.call.url).toContain(`/feeds/${FEED_2}/frames`);
    expect(rig.call.body.lines).toEqual(["SELECTED 1 2 3", "SELECTED 2 3 4", "SELECTED 3 4 5"]);
  });

  const FULLER = { ...START, players: [{ id: 1 }, { id: 2 }] };

  it.each([400, 413, 422])(
    "goes back to the start that worked when a fuller one is refused with %i",
    async (status) => {
      const rig = new Rig();
      const port = await rig.page();
      await rig.startFeed(port);
      rig.lines(port, ["SELECTED 1 2 3"]);
      rig.relay.received(port, FULLER);
      await settle();
      rig.call.answer(status, { detail: "unreadable" });
      await settle();
      expect(port.told).toContainEqual({ kind: "espnRefused" });
      expect(rig.call.body.players).toEqual(START.players);
      await rig.startFeed(port, FEED_2);
      rig.lines(port, ["SELECTED 2 3 4"]);
      await rig.tick(FLUSH_DELAY_MS);
      expect(rig.call.url).toContain(`/feeds/${FEED_2}/frames`);
      expect(rig.call.body.lines).toEqual(["SELECTED 1 2 3", "SELECTED 2 3 4"]);
      expect(port.told.filter((m) => m.kind === "espnProblem")).toEqual([]);
    },
  );

  it("gives up when the start it went back to is refused too", async () => {
    const rig = new Rig();
    const port = await rig.page();
    await rig.startFeed(port);
    rig.relay.received(port, FULLER);
    await settle();
    rig.call.answer(422);
    await settle();
    rig.call.answer(422);
    await settle();
    expect(port.last).toMatchObject({ kind: "espnProblem", fatal: true });
    expect(rig.calls).toHaveLength(3);
  });

  it("keeps the feed it has when a fuller start is too large to send", async () => {
    const rig = new Rig();
    const port = await rig.page();
    await rig.startFeed(port);
    rig.relay.received(port, { ...START, players: [{ name: "x".repeat(2_000_000) }] });
    await settle();
    expect(port.last).toEqual({ kind: "espnRefused" });
    rig.lines(port, ["SELECTED 1 2 3"]);
    await rig.tick(FLUSH_DELAY_MS);
    expect(rig.call.url).toContain(`/feeds/${FEED}/frames`);
    expect(rig.call.body.lines).toEqual(["SELECTED 1 2 3"]);
  });

  it("starts a feed with the token and passes on lines in order", async () => {
    const rig = new Rig();
    const port = await rig.page();
    expect(rig.call.url).toBe("https://otc.example.test/api/v1/espn/feeds");
    expect(rig.call.headers.Authorization).toBe(`Bearer ${"t".repeat(40)}`);
    expect(rig.call.body).toEqual({
      teamId: 4,
      leagueId: "77",
      season: "2027",
      league: { id: 77 },
      players: [{ id: 1 }],
      history: [PAST],
    });
    rig.lines(port, ["SELECTING 1 1000"]); // before the feed exists: kept
    await rig.startFeed(port);
    await rig.tick(0);
    expect(rig.call.url).toBe(`https://otc.example.test/api/v1/espn/feeds/${FEED}/frames`);
    expect(rig.call.body).toEqual({ writeKey: KEY, lines: ["SELECTING 1 1000"] });
    rig.lines(port, ["SELECTED 1 2 3"]); // while a request is out: waits for it
    rig.call.answer(200, {});
    await settle();
    await rig.tick(MIN_BATCH_GAP_MS);
    expect(rig.call.body.lines).toEqual(["SELECTED 1 2 3"]);
    expect(rig.calls).toHaveLength(3);
  });

  it("batches lines and keeps the feed alive when quiet", async () => {
    const rig = new Rig();
    const port = await rig.page();
    await rig.startFeed(port);
    rig.lines(
      port,
      Array.from({ length: BATCH }, (_, i) => `SELECTING ${i} 1`),
    );
    rig.lines(port, ["CLOCK 1 1 1"]);
    await rig.tick(FLUSH_DELAY_MS);
    expect(rig.call.body.lines).toHaveLength(BATCH);
    rig.call.answer(200, {});
    await settle();
    await rig.tick(MIN_BATCH_GAP_MS);
    expect(rig.call.body.lines).toEqual(["CLOCK 1 1 1"]);
    rig.call.answer(200, {});
    await settle();
    const before = rig.calls.length;
    expect(HEARTBEAT_MS).toBe(10_000);
    await rig.tick(HEARTBEAT_MS - 1);
    expect(rig.calls).toHaveLength(before);
    await rig.tick(1);
    expect(rig.calls).toHaveLength(before + 1);
    expect(rig.call.body.lines).toEqual([]);
  });

  it("sends a pick at once, but never faster than the server takes batches", async () => {
    const rig = new Rig();
    const port = await rig.page();
    await rig.startFeed(port);
    await rig.tick(0);
    rig.call.answer(200, {});
    await settle();
    await rig.tick(1_000);
    let before = rig.calls.length;
    rig.lines(port, ["SELECTED 1 2 3"]);
    await rig.tick(0);
    expect(rig.calls).toHaveLength(before + 1);
    rig.call.answer(200, {});
    await settle();
    before = rig.calls.length;
    rig.lines(port, ["SELECTED 2 3 4"]); // right after the last batch
    await rig.tick(MIN_BATCH_GAP_MS - 1);
    expect(rig.calls).toHaveLength(before);
    await rig.tick(1);
    expect(rig.call.body.lines).toEqual(["SELECTED 2 3 4"]);
  });

  it("keeps to the server's pace when lines come during a request", async () => {
    const rig = new Rig();
    const port = await rig.page();
    await rig.startFeed(port);
    await rig.tick(0);
    rig.call.answer(200, {});
    await settle();
    await rig.tick(1_000);
    rig.lines(port, ["BID 1 2 3 4 5"]);
    await rig.tick(0);
    const before = rig.calls.length;
    rig.lines(port, ["BID 2 2 3 5 5"]); // while that request is out
    rig.call.answer(200, {});
    await settle();
    await rig.tick(MIN_BATCH_GAP_MS - 1);
    expect(rig.calls).toHaveLength(before);
    await rig.tick(1);
    expect(rig.call.body.lines).toEqual(["BID 2 2 3 5 5"]);
  });

  it("tries a new pick soon rather than waiting out the back-off", async () => {
    const rig = new Rig();
    const port = await rig.page();
    await rig.startFeed(port);
    for (let i = 0; i < 6; i += 1) {
      await rig.tick(60_000); // each retry (1, 2, 4 ... seconds) falls due
      rig.call.fail();
      await settle();
    }
    const before = rig.calls.length;
    rig.lines(port, ["SELECTED 1 2 3"]); // the retry is 32 s off
    await rig.tick(MIN_BATCH_GAP_MS);
    expect(rig.calls).toHaveLength(before + 1);
    expect(rig.call.body.lines).toEqual(["SELECTED 1 2 3"]);
  });

  it("keeps a 429's Retry-After, whatever the room says meanwhile", async () => {
    const rig = new Rig();
    const port = await rig.page();
    await rig.startFeed(port);
    await rig.tick(0);
    rig.call.answer(429, { detail: "slow down" }, { "Retry-After": "5" });
    await settle();
    const before = rig.calls.length;
    rig.lines(port, ["SELECTED 1 2 3"]);
    await rig.tick(4_999);
    expect(rig.calls).toHaveLength(before);
    await rig.tick(1);
    expect(rig.call.body.lines).toEqual(["SELECTED 1 2 3"]);
  });

  it("sends a bidding war at no more than two batches a second", async () => {
    const rig = new Rig();
    const port = await rig.page();
    await rig.startFeed(port);
    await rig.tick(0);
    rig.call.answer(200, {});
    await settle();
    await rig.tick(1_000);
    const before = rig.calls.length;
    let answered = before;
    for (let i = 0; i < 100; i += 1) {
      rig.lines(port, [`BID 1 2 3 ${i} 5`]);
      await rig.tick(100); // ten bids a second, each answered 100 ms later
      if (rig.calls.length > answered) {
        answered = rig.calls.length;
        rig.call.answer(200, {});
        await settle();
      }
    }
    const batches = rig.calls.length - before;
    expect(batches).toBeGreaterThanOrEqual(10);
    expect(batches).toBeLessThanOrEqual((100 * 100) / MIN_BATCH_GAP_MS + 1);
  });

  it("is not put off for ever by a room that keeps talking", async () => {
    const rig = new Rig();
    const port = await rig.page();
    await rig.startFeed(port);
    await rig.tick(0);
    rig.call.answer(200, {});
    await settle();
    await rig.tick(1_000);
    const before = rig.calls.length;
    for (let i = 0; i < 4; i += 1) {
      rig.lines(port, [`CLOCK ${i} 1 1`]);
      await rig.tick(FLUSH_DELAY_MS / 2);
    }
    expect(rig.calls.length).toBeGreaterThan(before);
  });

  it("keeps at most MAX_LINES lines", async () => {
    const rig = new Rig();
    const port = await rig.page();
    for (let i = 0; i < MAX_LINES / BATCH + 2; i += 1)
      rig.lines(
        port,
        Array.from({ length: BATCH }, (_, j) => `SELECTING ${i} ${j}`),
      );
    await rig.startFeed(port);
    await rig.tick(0);
    expect(rig.call.body.lines).toHaveLength(BATCH);
    expect((rig.call.body.lines as string[])[0]).toBe("SELECTING 2 0");
  });

  it("starts a new feed with every line when the server ended the old one", async () => {
    const rig = new Rig();
    const port = await rig.page();
    await rig.startFeed(port);
    rig.lines(port, ["SELECTED 1 2 3"]);
    await rig.tick(FLUSH_DELAY_MS);
    rig.call.answer(200, {});
    await settle();
    rig.lines(port, ["SELECTED 2 3 4"]);
    await rig.tick(MIN_BATCH_GAP_MS);
    rig.call.answer(404, { detail: "gone" });
    await settle();
    expect(rig.call.url).toMatch(/\/feeds$/);
    await rig.startFeed(port, FEED_2);
    await rig.tick(0);
    expect(rig.call.url).toContain(FEED_2);
    expect(rig.call.body.lines).toEqual(["SELECTED 1 2 3", "SELECTED 2 3 4"]);
  });

  it("keeps a draft going through two minutes of the host's 404, then carries on when the server is back", async () => {
    const rig = new Rig({ maxRestarts: 1 });
    const port = await rig.page();
    await rig.startFeed(port);
    rig.lines(port, ["SELECTED 1 2 3"]);
    await rig.tick(FLUSH_DELAY_MS);
    const host = { status: "error", code: 404, message: "Application not found" };
    // More answers than maxRestarts: it is never read as "the feed was ended".
    const before = rig.calls.length;
    for (let waited = 0; waited < 120_000; waited += 60_000) {
      const count = rig.calls.length;
      rig.call.answer(404, host);
      await settle();
      expect(port.last).toEqual({
        kind: "espnProblem",
        detail: "We're switched off; trying again.",
        fatal: false,
      });
      expect(rig.call.url).toContain(FEED);
      await rig.tick(60_000);
      expect(rig.calls.length).toBe(count + 1);
    }
    expect(rig.calls.length).toBeGreaterThan(before + 1);
    expect(rig.calls.every((c) => !c.url.endsWith("/feeds") || c === rig.calls[0])).toBe(true);
    rig.call.answer(200, {});
    await settle();
    expect(rig.call.body.lines).toEqual(["SELECTED 1 2 3"]);
    rig.lines(port, ["SELECTED 2 3 4"]);
    await rig.tick(MIN_BATCH_GAP_MS + FLUSH_DELAY_MS);
    expect(rig.call.body.lines).toEqual(["SELECTED 2 3 4"]);
    expect(port.told.some((m) => m.kind === "espnProblem" && m.fatal)).toBe(false);
  });

  it("tells the host's 502 from a start the same way", async () => {
    const rig = new Rig();
    const port = await rig.page();
    rig.call.answer(502, undefined);
    await settle();
    expect(port.last).toEqual({
      kind: "espnProblem",
      detail: "We're switched off; trying again.",
      fatal: false,
    });
  });

  it.each([
    ["a league of the person's", { id: 77 }, "77"],
    [
      "a room of ESPN's mock draft lobby",
      { id: 77, settings: { draftSettings: { leagueSubType: "MOCKDRAFT_LOBBY" } } },
      null,
    ],
  ])("says at the end which league to keep: %s", async (_, league, kept) => {
    const rig = new Rig();
    const port = await rig.page({ ...START, league });
    await rig.startFeed(port);
    rig.lines(port, ["SELECTED 1 2 3"]);
    await rig.tick(FLUSH_DELAY_MS);
    rig.call.answer(200, { complete: true });
    await settle();
    expect(rig.over).toEqual([true]);
    expect(rig.rooms).toEqual([kept]);
  });

  it("asks for nothing more once the server says the draft is complete", async () => {
    const rig = new Rig();
    const port = await rig.page();
    await rig.startFeed(port);
    rig.lines(port, ["SELECTED 1 2 3"]);
    await rig.tick(FLUSH_DELAY_MS);
    rig.call.answer(200, { complete: true });
    await settle();
    const count = rig.calls.length;
    rig.lines(port, ["CLOCK 1 0"]);
    await rig.tick(10 * 60_000);
    expect(rig.calls).toHaveLength(count);
    expect(port.closed).toBe(false);
    expect(port.told.at(-1)).toEqual({ kind: "espnFinished" });
    expect(rig.over).toEqual([true]);
  });

  it("wakes a finished draft for a pick: one new feed, told every line", async () => {
    const rig = new Rig();
    const port = await rig.page();
    await rig.startFeed(port);
    rig.lines(port, ["SELECTED 1 2 3"]);
    await rig.tick(FLUSH_DELAY_MS);
    rig.call.answer(200, { complete: true });
    await settle();
    rig.lines(port, ["SELECTING 2", "SELECTED 2 3 4"]);
    await rig.tick(MIN_BATCH_GAP_MS);
    expect(rig.call.url).toContain(FEED);
    rig.call.answer(404, { detail: "gone" });
    await settle();
    await rig.startFeed(port, FEED_2);
    await rig.tick(0);
    expect(rig.call.body.lines).toEqual(["SELECTED 1 2 3", "SELECTING 2", "SELECTED 2 3 4"]);
    rig.call.answer(200, { complete: true });
    await settle();
    const count = rig.calls.length;
    await rig.tick(10 * 60_000);
    expect(rig.calls).toHaveLength(count);
    expect(rig.calls.filter((c) => c.url.endsWith("/feeds"))).toHaveLength(2);
  });

  it("goes on with a finished board's feed when it takes the pick", async () => {
    const rig = new Rig();
    const port = await rig.page();
    await rig.startFeed(port);
    rig.lines(port, ["SELECTED 1 2 3"]);
    await rig.tick(FLUSH_DELAY_MS);
    rig.call.answer(200, { complete: true });
    await settle();
    rig.lines(port, ["SELECTED 2 3 4"]);
    await rig.tick(MIN_BATCH_GAP_MS);
    rig.call.answer(200, { complete: false });
    await settle();
    await rig.tick(HEARTBEAT_MS);
    expect(rig.call.body.lines).toEqual([]);
  });

  it("falls silent on a page opened after the draft ended", async () => {
    const rig = new Rig();
    const port = await rig.page();
    rig.lines(port, ["INIT {}", "CLOCK 1 0"]);
    await rig.startFeed(port);
    await rig.tick(0);
    rig.call.answer(200, { complete: true });
    await settle();
    const count = rig.calls.length;
    await rig.tick(10 * 60_000);
    expect(rig.calls).toHaveLength(count);
  });

  it("sends the picks a complete answer had not reached", async () => {
    const rig = new Rig();
    const port = await rig.page();
    const lines = Array.from({ length: BATCH }, (_, i) => `CLOCK ${i}`);
    rig.lines(port, lines);
    rig.lines(port, ["SELECTED 2 3 4"]);
    await rig.startFeed(port);
    await rig.tick(0);
    rig.call.answer(200, { complete: true });
    await settle();
    await rig.tick(MIN_BATCH_GAP_MS);
    expect(rig.call.body.lines).toEqual(["SELECTED 2 3 4"]);
  });

  it("does not forget earlier restarts on an answer that says complete", async () => {
    const rig = new Rig({ maxRestarts: 1 });
    const port = await rig.page();
    await rig.startFeed(port);
    rig.lines(port, ["SELECTED 1 2 3"]);
    await rig.tick(FLUSH_DELAY_MS);
    rig.call.answer(404, {});
    await settle();
    await rig.startFeed(port, FEED_2);
    await rig.tick(0);
    rig.call.answer(200, { complete: true });
    await settle();
    rig.lines(port, ["SELECTED 2 3 4"]);
    await rig.tick(MIN_BATCH_GAP_MS);
    rig.call.answer(404, {});
    await settle();
    expect(port.last).toMatchObject({ kind: "espnProblem", fatal: true });
  });

  it("gives up after too many restarts", async () => {
    const rig = new Rig({ maxRestarts: 1 });
    const port = await rig.page();
    await rig.startFeed(port);
    rig.lines(port, ["A"]);
    await rig.tick(FLUSH_DELAY_MS);
    rig.call.answer(403, {});
    await settle();
    await rig.startFeed(port);
    await rig.tick(0);
    rig.call.answer(404, {});
    await settle();
    expect(port.last).toMatchObject({ kind: "espnProblem", fatal: true });
    const count = rig.calls.length;
    await rig.tick(120_000);
    expect(rig.calls).toHaveLength(count);
  });

  it("says why when the server refuses to start a feed with a 429", async () => {
    const rig = new Rig();
    const port = await rig.page();
    rig.call.answer(429, { detail: "your account is already following 3 drafts, its limit" });
    await settle();
    expect(port.last).toEqual({
      kind: "espnProblem",
      detail: "your account is already following 3 drafts, its limit; trying again.",
      fatal: false,
    });
  });

  it("tries again later, slower each time, then stops", async () => {
    const rig = new Rig({ maxFailures: 3, giveUpSeconds: 0 });
    const port = await rig.page();
    rig.call.fail();
    await settle();
    expect(port.last).toEqual({
      kind: "espnProblem",
      detail: "We can't connect; trying again.",
      fatal: false,
    });
    await rig.tick(999);
    expect(rig.calls).toHaveLength(1);
    await rig.tick(1);
    expect(rig.calls).toHaveLength(2);
    rig.call.answer(503, {}, { "Retry-After": "7" });
    await settle();
    expect(port.last).toMatchObject({ detail: "We're busy right now; trying again." });
    await rig.tick(6999);
    expect(rig.calls).toHaveLength(2);
    await rig.tick(1);
    expect(rig.calls).toHaveLength(3);
    rig.call.answer(500, {}, { "Retry-After": "soon" });
    await settle();
    await rig.tick(4000);
    rig.call.answer(500, {});
    await settle();
    expect(port.last).toMatchObject({ kind: "espnProblem", fatal: true });
    await rig.tick(120_000);
    expect(rig.calls).toHaveLength(4);
  });

  it("gives up on a request that never answers", async () => {
    const rig = new Rig();
    const port = await rig.page();
    await rig.tick(15_000);
    expect(rig.calls[0]?.signal.aborted).toBe(true);
    expect(port.last).toMatchObject({ kind: "espnProblem", fatal: false });
  });

  it.each([
    [401, undefined, "You're not signed in any more. Open the settings and sign in again."],
    [422, { detail: "this league can't be followed" }, "this league can't be followed"],
    [400, undefined, "Something went wrong on our side. Try again in a minute. (400)"],
  ])("tells the page when the server refuses the league (%i)", async (status, body, detail) => {
    const rig = new Rig();
    const port = await rig.page();
    rig.call.answer(status, body);
    await settle();
    expect(port.last).toEqual({ kind: "espnProblem", detail, fatal: true });
  });

  it.each([
    { feedId: "nope", writeKey: KEY },
    { feedId: FEED, writeKey: "short" },
    null,
    undefined,
  ])("refuses a start answer it can't read: %j", async (body) => {
    const rig = new Rig();
    const port = await rig.page();
    rig.call.answer(201, body);
    await settle();
    expect(port.last).toMatchObject({ kind: "espnProblem", fatal: true });
  });

  it("finds no slot when the page names no team", async () => {
    const rig = new Rig();
    const port = new Port();
    rig.relay.connected(port);
    rig.relay.received(port, { ...START, room: { ...ROOM, teamId: null } });
    await settle();
    rig.call.answer(201, started());
    await settle();
    expect(port.last).toEqual({ kind: "espnFeed", feedId: FEED, slot: null });
  });

  it("takes team 1's room, and gives it its own draft slot wherever it is listed", async () => {
    const rig = new Rig();
    const port = new Port();
    rig.relay.connected(port);
    rig.relay.received(port, { ...START, room: { ...ROOM, teamId: 1 } });
    await settle();
    rig.call.answer(201, {
      feedId: FEED,
      writeKey: KEY,
      context: {
        managers: [
          { platformId: "1", draftSlot: 7 },
          { platformId: "4", draftSlot: 2 },
        ],
      },
    });
    await settle();
    expect(port.last).toEqual({ kind: "espnFeed", feedId: FEED, slot: 7 });
  });

  it("gives the new feed every line when the old feed's answer arrives late", async () => {
    const rig = new Rig();
    const port = await rig.page();
    await rig.startFeed(port);
    rig.lines(port, ["SELECTED 1 2 3", "SELECTED 2 3 4"]);
    await rig.tick(FLUSH_DELAY_MS);
    const stale = rig.call;
    rig.relay.received(port, { ...START, players: [{ id: 1 }, { id: 2 }] });
    await settle();
    await rig.startFeed(port, FEED_2);
    stale.answer(200);
    await settle();
    await rig.tick(MIN_BATCH_GAP_MS);
    expect(rig.call.url).toContain(`/feeds/${FEED_2}/frames`);
    expect(rig.call.body.lines).toEqual(["SELECTED 1 2 3", "SELECTED 2 3 4"]);
  });

  it("skips only the refused batch of a long replay", async () => {
    const rig = new Rig();
    const port = await rig.page();
    rig.lines(
      port,
      Array.from({ length: BATCH }, (_, i) => `SELECTING ${i}`),
    );
    rig.lines(port, ["SELECTED 1 2 3"]);
    await rig.startFeed(port);
    await rig.tick(0);
    rig.call.answer(413, {});
    await settle();
    await rig.tick(MIN_BATCH_GAP_MS);
    expect(rig.call.body.lines).toEqual(["SELECTED 1 2 3"]);
  });

  it.each([413, 422])(
    "skips a batch the server can't take (%i), and stops on a refused token",
    async (status) => {
      const rig = new Rig();
      const port = await rig.page();
      await rig.startFeed(port);
      rig.lines(port, ["A"]);
      await rig.tick(FLUSH_DELAY_MS);
      rig.call.answer(status, {});
      await settle();
      expect(rig.logs).toEqual([`ESPN lines refused (${String(status)}); skipped`]);
      rig.lines(port, ["B"]);
      await rig.tick(MIN_BATCH_GAP_MS);
      expect(rig.call.body.lines).toEqual(["B"]);
      rig.call.answer(401, {});
      await settle();
      expect(port.last).toMatchObject({
        detail: "You're not signed in any more. Open the settings and sign in again.",
      });
    },
  );

  it("sends the same lines again after a busy server or a lost connection", async () => {
    const rig = new Rig();
    const port = await rig.page();
    await rig.startFeed(port);
    rig.lines(port, ["A", "B"]);
    await rig.tick(FLUSH_DELAY_MS);
    rig.call.answer(500, {});
    await settle();
    expect(port.last).toEqual({
      kind: "espnProblem",
      detail: "We're busy right now; trying again.",
      fatal: false,
    });
    await rig.tick(1000);
    expect(rig.call.body.lines).toEqual(["A", "B"]);
    rig.call.fail();
    await settle();
    expect(port.last).toMatchObject({ detail: "We can't connect; trying again." });
    await rig.tick(2000);
    expect(rig.call.body.lines).toEqual(["A", "B"]);
    rig.call.answer(200, {});
    await settle();
    expect(rig.calls).toHaveLength(4);
  });

  it("rides out a network down for minutes while the room's clock ticks", async () => {
    // The room sends a CLOCK line every 5 s, and each new line tries the server at
    // once: 30 failures came in 2.5 minutes, and a home network down that long ended
    // the capture until the page was reloaded.
    const rig = new Rig();
    const port = await rig.page();
    await rig.startFeed(port);
    for (let second = 0; second < 10 * 60; second += 5) {
      rig.lines(port, [`CLOCK 6 ${String(30_000 - second * 1000)} 3`]);
      await rig.tick(FLUSH_DELAY_MS);
      for (const call of rig.calls) call.fail();
      await settle();
      await rig.tick(5000 - FLUSH_DELAY_MS);
      for (const call of rig.calls) call.fail();
      await settle();
    }
    expect(port.told.filter((m) => m.kind === "espnProblem" && m.fatal)).toEqual([]);
    const tried = rig.calls.length;
    expect(tried).toBeLessThan(200); // not a request per tick and more
    rig.lines(port, ["SELECTED 3 4429795 1"]);
    await rig.tick(60_000);
    expect(rig.calls.length).toBeGreaterThan(tried);
    rig.call.answer(200, {});
    await settle();
    expect(rig.call.body.lines).toContain("SELECTED 3 4429795 1");
  });

  it("counts the half hour from the start of each outage, not the first", async () => {
    const rig = new Rig({ maxFailures: 3 });
    const port = await rig.page();
    await rig.startFeed(port);
    const outage = async (): Promise<void> => {
      for (let i = 0; i < 5; i += 1) {
        rig.lines(port, [`CLOCK ${String(i)}`]);
        await rig.tick(FLUSH_DELAY_MS);
        rig.call.fail();
        await settle();
      }
    };
    await outage(); // a short one, then the server answers again
    rig.lines(port, ["SELECTED 3 1 1"]);
    await rig.tick(FLUSH_DELAY_MS);
    rig.call.answer(200, {});
    await settle();
    await rig.tick(40 * 60_000); // forty quiet minutes of heartbeats
    for (const call of rig.calls) call.answer(200, {});
    await settle();
    await outage(); // a second short one: past maxFailures, but only seconds long
    expect(port.told.filter((m) => m.kind === "espnProblem" && m.fatal)).toEqual([]);
  });

  it("counts the half hour afresh after a feed starts", async () => {
    const rig = new Rig({ maxFailures: 3 });
    const port = await rig.page();
    rig.call.fail(); // the first start fails, then works
    await settle();
    await rig.tick(1000);
    await rig.startFeed(port);
    await rig.tick(40 * 60_000);
    for (let i = 0; i < 5; i += 1) {
      rig.lines(port, [`CLOCK ${String(i)}`]);
      await rig.tick(FLUSH_DELAY_MS);
      rig.call.fail();
      await settle();
    }
    expect(port.told.filter((m) => m.kind === "espnProblem" && m.fatal)).toEqual([]);
  });

  it("gives up only after maxFailures and half an hour", async () => {
    const rig = new Rig({ maxFailures: 3 });
    const port = await rig.page();
    for (let i = 0; i < 40; i += 1) {
      rig.call.fail();
      await settle();
      if (port.last?.kind === "espnProblem" && port.last.fatal) break;
      await rig.tick(60_000);
    }
    expect(port.last).toMatchObject({ kind: "espnProblem", fatal: true });
    expect(rig.timers.now()).toBeGreaterThanOrEqual(30 * 60_000);
    expect(rig.timers.now()).toBeLessThan(32 * 60_000);
  });

  it("tells the page when no server is set up or settings can't be read", async () => {
    const rig = new Rig();
    rig.settings = { serverUrl: "", token: "" };
    const port = await rig.page();
    expect(rig.calls).toHaveLength(0);
    expect(port.last).toEqual({
      kind: "espnProblem",
      detail: "Nothing is set up yet.",
      fatal: true,
    });
    rig.settings = { serverUrl: "ftp://x", token: "" };
    rig.relay.received(port, START);
    await settle();
    expect(port.last).toMatchObject({ kind: "espnProblem", fatal: true });
    rig.settingsFail = true;
    rig.relay.received(port, START);
    await settle();
    expect(port.last).toMatchObject({ detail: "The saved settings could not be read." });
  });

  it("sends no token header without a token", async () => {
    const rig = new Rig();
    rig.settings = { serverUrl: "http://127.0.0.1:8000", token: "" };
    await rig.page();
    expect(rig.call.headers.Authorization).toBeUndefined();
  });

  it("starts again on new settings, dropping the old answer", async () => {
    const rig = new Rig();
    const port = await rig.page();
    const first = rig.call;
    rig.settings = { serverUrl: "https://other.example.test", token: "u".repeat(40) };
    rig.relay.settingsChanged();
    await settle();
    expect(rig.call.url).toBe("https://other.example.test/api/v1/espn/feeds");
    first.answer(201, started(FEED_2));
    await settle();
    expect(port.told).toEqual([]);
    await rig.startFeed(port);
  });

  it("moves a running feed to a server on this computer, and the reloaded page fills it with the whole board", async () => {
    // The draft-night backup (docs/DRAFT_DAY.md): the owner saves http://127.0.0.1:8000
    // with no key while a feed on the real server is running, then reloads the draft tab.
    const rig = new Rig();
    const port = await rig.page();
    await rig.startFeed(port);
    rig.lines(port, ["SELECTED 1 2 3"]);
    await rig.tick(FLUSH_DELAY_MS);
    expect(rig.call.url).toBe(`https://otc.example.test/api/v1/espn/feeds/${FEED}/frames`);

    rig.settings = { serverUrl: "http://127.0.0.1:8000", token: "" };
    rig.relay.settingsChanged();
    await settle();
    expect(rig.call.url).toBe("http://127.0.0.1:8000/api/v1/espn/feeds");
    expect(rig.call.headers.Authorization).toBeUndefined();
    await rig.startFeed(port, FEED_2);

    // The page reloads: a new page connects and starts again, and the room sends its
    // INIT, the whole board so far. All of it goes to the feed on this computer.
    rig.relay.disconnected(port);
    const reloaded = new Port();
    rig.relay.connected(reloaded);
    rig.relay.received(reloaded, START);
    await settle();
    expect(rig.call.url).toBe("http://127.0.0.1:8000/api/v1/espn/feeds");
    expect(rig.call.headers.Authorization).toBeUndefined();
    await rig.startFeed(reloaded, FEED_2);
    rig.lines(reloaded, ["INIT whole-board-so-far", "SELECTING 4 30000"]);
    await rig.tick(FLUSH_DELAY_MS);
    expect(rig.call.url).toBe(`http://127.0.0.1:8000/api/v1/espn/feeds/${FEED_2}/frames`);
    expect(rig.call.body.lines).toEqual(["INIT whole-board-so-far", "SELECTING 4 30000"]);
    // Nothing more went to the old server after the switch: its start and one frames call.
    expect(rig.calls.filter((c) => c.url.startsWith("https://otc.example.test"))).toHaveLength(2);
  });

  it("refuses a league too large to send", async () => {
    const rig = new Rig();
    const port = new Port();
    rig.relay.connected(port);
    rig.relay.received(port, { ...START, league: { blob: "x".repeat(2_000_001) } });
    await settle();
    expect(rig.calls).toHaveLength(0);
    expect(port.last).toMatchObject({ detail: "The league is too large to send." });
  });

  it("forgets a page that went away, and ignores what it can't read", async () => {
    const rig = new Rig();
    const port = await rig.page();
    rig.relay.received(port, { kind: "nonsense" });
    rig.relay.received(port, { kind: "ping" });
    rig.relay.received(new Port(), START);
    rig.relay.disconnected(port);
    rig.relay.disconnected(port);
    expect(rig.relay.size).toBe(0);
    rig.call.answer(201, started());
    await settle();
    expect(port.told).toEqual([]);
    await rig.tick(120_000);
    expect(rig.calls).toHaveLength(1);
  });

  it("says goodbye and stops beating while the room isn't heard, until a line", async () => {
    const rig = new Rig();
    const port = await rig.page();
    await rig.startFeed(port);
    await rig.tick(0);
    rig.call.answer(200, {});
    await settle();
    rig.relay.received(port, { kind: "espnQuiet" });
    rig.relay.received(port, { kind: "espnQuiet" });
    await settle();
    expect(rig.call.url).toBe(`https://otc.example.test/api/v1/espn/feeds/${FEED}/goodbye`);
    const after = rig.calls.length;
    await rig.tick(10 * HEARTBEAT_MS);
    expect(rig.calls).toHaveLength(after);
    rig.lines(port, ["CLOCK 6 30000 1"]);
    await rig.tick(FLUSH_DELAY_MS);
    expect(rig.call.url).toMatch(/\/frames$/);
    rig.call.answer(200, {});
    await settle();
    await rig.tick(HEARTBEAT_MS);
    expect(rig.calls.length).toBeGreaterThan(after + 1);
  });

  it("says goodbye after a batch on the way, not before it", async () => {
    const rig = new Rig();
    const port = await rig.page();
    await rig.startFeed(port);
    await rig.tick(0);
    rig.call.answer(200, {});
    await settle();
    rig.lines(port, ["CLOCK 6 30000 1"]);
    await rig.tick(1_000);
    const batch = rig.call;
    expect(batch.body.lines).toEqual(["CLOCK 6 30000 1"]);
    rig.relay.received(port, { kind: "espnQuiet" });
    await settle();
    expect(rig.call).toBe(batch);
    batch.answer(200, {});
    await settle();
    expect(rig.call.url).toMatch(/\/goodbye$/);
  });

  it("tells the server once, with the write key, when the draft tab's port closes", async () => {
    const rig = new Rig();
    const port = await rig.page();
    await rig.startFeed(port);
    const before = rig.calls.length;
    rig.relay.disconnected(port);
    rig.relay.disconnected(port);
    await settle();
    expect(rig.calls).toHaveLength(before + 1);
    expect(rig.call.url).toBe(`https://otc.example.test/api/v1/espn/feeds/${FEED}/goodbye`);
    expect(rig.call.body).toEqual({ writeKey: KEY });
    expect(rig.call.headers.Authorization).toBe(`Bearer ${"t".repeat(40)}`);
    rig.call.answer(204);
    await settle();
    await rig.tick(120_000);
    expect(rig.calls).toHaveLength(before + 1);
  });

  it("says nothing when no feed has started, and ignores an older server's 404", async () => {
    const rig = new Rig();
    const early = await rig.page();
    rig.relay.disconnected(early);
    await settle();
    expect(rig.calls).toHaveLength(1); // only the start itself
    const rig2 = new Rig();
    const port = await rig2.page();
    await rig2.startFeed(port);
    rig2.relay.disconnected(port);
    await settle();
    rig2.call.answer(404, { detail: "Not Found" });
    await settle();
    await rig2.tick(120_000);
    expect(rig2.logs).toEqual([]);
    expect(rig2.calls.filter((c) => c.url.endsWith("/goodbye"))).toHaveLength(1);
  });

  it("does not wait on a goodbye that never answers, and a failed one is not retried", async () => {
    const rig = new Rig();
    const port = await rig.page();
    await rig.startFeed(port);
    rig.relay.disconnected(port);
    await settle();
    rig.call.fail();
    await settle();
    await rig.tick(120_000);
    expect(rig.calls.filter((c) => c.url.endsWith("/goodbye"))).toHaveLength(1);
  });

  it("drops a page whose port broke", async () => {
    const rig = new Rig();
    const port = await rig.page();
    port.breaks = true;
    rig.call.answer(201, started());
    await settle();
    expect(rig.relay.size).toBe(0);
  });

  it("follows at most eight pages", () => {
    const rig = new Rig();
    const ports = Array.from({ length: 9 }, () => new Port());
    for (const port of ports) rig.relay.connected(port);
    expect(rig.relay.size).toBe(8);
    expect(ports[8]?.closed).toBe(true);
  });

  it("gives up on a started feed whose answer never finishes arriving, and starts again", async () => {
    const rig = new Rig();
    const port = await rig.page();
    rig.call.answerSlowly(201); // the body never comes
    await settle();
    await rig.tick(15_000);
    expect(port.last).toMatchObject({ kind: "espnProblem", fatal: false });
    await rig.tick(1_000);
    expect(rig.calls).toHaveLength(2);
    expect(rig.call.url).toBe("https://otc.example.test/api/v1/espn/feeds");
    await rig.startFeed(port);
  });

  it("gives up on a refusal whose reason never finishes arriving, and tries again", async () => {
    const rig = new Rig();
    const port = await rig.page();
    rig.call.answerSlowly(429);
    await settle();
    await rig.tick(15_000);
    expect(port.last).toMatchObject({ kind: "espnProblem", fatal: false });
    await rig.tick(1_000);
    expect(rig.calls).toHaveLength(2);
  });

  it("says a fatal refusal even when its reason never finishes arriving", async () => {
    const rig = new Rig();
    const port = await rig.page();
    rig.call.answerSlowly(422);
    await settle();
    await rig.tick(15_000);
    expect(port.last).toMatchObject({ kind: "espnProblem" });
  });

  it("does not let a slow refusal for old settings end the feed started on new ones", async () => {
    const rig = new Rig();
    const port = await rig.page();
    const give = rig.call.answerSlowly(429);
    await settle();
    // New settings while the refusal's reason is still on its way: a new start.
    rig.settings = { serverUrl: "https://other.example.test", token: "u".repeat(40) };
    rig.relay.settingsChanged();
    await settle();
    expect(rig.calls).toHaveLength(2);
    const second = rig.call;
    give({ detail: "your account is already following 3 drafts, its limit" });
    await settle();
    // The old refusal is about settings that are gone: it neither speaks nor retries.
    expect(port.told).toEqual([]);
    await rig.tick(2_000);
    expect(rig.calls).toHaveLength(2);
    second.answer(201, started(FEED_2));
    await settle();
    expect(port.last).toEqual({ kind: "espnFeed", feedId: FEED_2, slot: 3 });
    await rig.tick(60_000);
    expect(rig.calls.filter((c) => c.url.endsWith("/api/v1/espn/feeds"))).toHaveLength(2);
  });

  describe("two pages of one league", () => {
    const GRACE_MS = 3_000;

    /** A server that behaves like the real one for one account and one league: a new
     * feed ends the account's open one, an ended feed's batch gets a 409 naming the
     * newest feed while that one leads, and a 404 once it was told goodbye (past the
     * grace) or never existed. */
    class Server {
      private open: string | null = null;
      private readonly moved = new Map<string, string>();
      private byeAt: number | null = null;
      private lastLines = 0;
      private next = 0;
      private answered = 0;
      started = 0;
      readonly lines = new Map<string, string[]>();

      constructor(private readonly rig: Rig) {}

      private id(): string {
        this.next += 1;
        return `espn-${this.next.toString(16).padStart(32, "0")}`;
      }

      private leaderOf(of: string): string | null {
        let latest = of;
        while (this.moved.has(latest)) latest = this.moved.get(latest) as string;
        if (latest === of || latest !== this.open) return null;
        const gone = this.byeAt !== null && this.rig.timers.now() - this.byeAt >= GRACE_MS;
        return gone ? null : latest;
      }

      /** Forget everything, as a restart does. */
      restart(): void {
        this.open = null;
        this.moved.clear();
        this.byeAt = null;
      }

      /** The real server's rule: heartbeats alone keep a leader; a follower's line takes
       * the lead only from one that has had none for 40 s. */
      private leader(of: string, heard: boolean): string | null {
        const lead = this.leaderOf(of);
        if (lead === null) return null;
        return heard && this.rig.timers.now() - this.lastLines >= 40_000 ? null : lead;
      }

      /** Answer every request that has come in since the last call. */
      async pump(): Promise<void> {
        while (this.answered < this.rig.calls.length) {
          const call = this.rig.calls[this.answered] as Call;
          this.answered += 1;
          const path = call.url.replace("https://otc.example.test/api/v1/espn/feeds", "");
          if (path === "") {
            const feedId = this.id();
            if (this.open !== null) this.moved.set(this.open, feedId);
            this.open = feedId;
            this.byeAt = null;
            this.started += 1;
            this.lastLines = this.rig.timers.now();
            this.lines.set(feedId, []);
            call.answer(201, started(feedId));
          } else if (path.endsWith("/goodbye")) {
            if (path.slice(1, -"/goodbye".length) === this.open) this.byeAt = this.rig.timers.now();
            call.answer(204);
          } else {
            const feedId = path.slice(1, -"/frames".length);
            if (feedId === this.open) {
              this.byeAt = null;
              const sent = call.body.lines as string[];
              if (sent.length > 0) this.lastLines = this.rig.timers.now();
              this.lines.get(feedId)?.push(...sent);
              call.answer(200, { lines: 0 });
            } else {
              const leader = this.leader(feedId, (call.body.lines as string[]).length > 0);
              if (leader !== null) call.answer(409, { movedTo: leader });
              else call.answer(404, { detail: "no such feed" });
            }
          }
          await settle();
        }
      }
    }

    async function run(
      rig: Rig,
      server: Server,
      ms: number,
      talk: () => void = () => undefined,
      step = 1_000,
    ): Promise<void> {
      for (let t = 0; t < ms; t += step) {
        // A live room says something every 5 seconds.
        if (t % 5_000 === 0) talk();
        await rig.tick(step);
        await server.pump();
      }
    }

    async function twoPages(): Promise<{ rig: Rig; server: Server; a: Port; b: Port }> {
      const rig = new Rig();
      const server = new Server(rig);
      const a = new Port();
      rig.relay.connected(a);
      rig.relay.received(a, START);
      await settle();
      await server.pump();
      rig.lines(a, ["A1", "A2"]);
      const b = new Port();
      rig.relay.connected(b);
      rig.relay.received(b, START);
      await settle();
      await server.pump();
      rig.lines(b, ["A1", "A2"]);
      return { rig, server, a, b };
    }

    it("starts no more than two feeds in ten minutes, and both pages hold the same one", async () => {
      const { rig, server, a, b } = await twoPages();
      await run(rig, server, 600_000);
      expect(server.started).toBe(2);
      const newest = [...server.lines.keys()].at(-1);
      expect(a.last).toEqual({ kind: "espnFeed", feedId: newest, slot: 3 });
      expect(b.last).toEqual({ kind: "espnFeed", feedId: newest, slot: 3 });
      expect(server.lines.get(newest as string)).toEqual(["A1", "A2"]);
      // The follower sends nothing but an empty batch every heartbeat.
      const asked = rig.calls.filter((c) => c.url.includes(`/${[...server.lines.keys()][0]}/`));
      expect(asked.length).toBeGreaterThan(10);
      expect(asked.slice(1).every((c) => (c.body.lines as unknown[]).length === 0)).toBe(true);
    });

    it("keeps a following page's lines, and sends them to its own feed when it takes over", async () => {
      const { rig, server, a, b } = await twoPages();
      await run(rig, server, 30_000);
      rig.lines(a, ["A3"]);
      rig.lines(b, ["A3"]);
      await run(rig, server, 5_000);
      const newest = [...server.lines.keys()].at(-1) as string;
      expect(server.lines.get(newest)).toEqual(["A1", "A2", "A3"]);
      // The leader's tab closes: the follower starts its own feed within a heartbeat
      // plus the grace, with every line.
      rig.relay.disconnected(b);
      await run(rig, server, HEARTBEAT_MS + GRACE_MS + 2_000);
      expect(server.started).toBe(3);
      const mine = [...server.lines.keys()].at(-1) as string;
      expect(mine).not.toBe(newest);
      expect(server.lines.get(mine)).toEqual(["A1", "A2", "A3"]);
      expect(a.last).toEqual({ kind: "espnFeed", feedId: mine, slot: 3 });
      await run(rig, server, 120_000);
      expect(server.started).toBe(3);
    });

    it("settles on one feed after a server restart with two pages open", async () => {
      const { rig, server, a, b } = await twoPages();
      await run(rig, server, 30_000);
      server.restart();
      await run(rig, server, 300_000);
      // Each page may start one feed (the second ends the first), never more.
      expect(server.started).toBeLessThanOrEqual(4);
      const newest = [...server.lines.keys()].at(-1);
      expect(a.last).toMatchObject({ kind: "espnFeed", feedId: newest });
      expect(b.last).toMatchObject({ kind: "espnFeed", feedId: newest });
      expect(server.lines.get(newest as string)).toEqual(["A1", "A2"]);
    });

    it("doesn't take the lead back when a following page finishes reading ESPN's lists", async () => {
      const { rig, server, a, b } = await twoPages();
      await run(rig, server, 30_000);
      const newest = [...server.lines.keys()].at(-1) as string;
      expect(a.last).toMatchObject({ feedId: newest });
      // ESPN threw the older page out of the room when the newer one joined; only its
      // reading of the player list went on.
      const fuller = { ...START, players: [{ id: 1 }, { id: 2 }] };
      rig.relay.received(a, fuller);
      rig.lines(b, ["A3"]);
      await run(rig, server, 60_000);
      expect(server.started).toBe(2);
      expect(server.lines.get(newest)).toEqual(["A1", "A2", "A3"]);
      expect(b.last).toMatchObject({ feedId: newest });
      // Once the newer page closes, the fuller start is the one it goes on with.
      rig.relay.disconnected(b);
      await run(rig, server, HEARTBEAT_MS + GRACE_MS + 2_000);
      expect(server.started).toBe(3);
      const feeds = rig.calls.filter((c) => c.url.endsWith("/espn/feeds"));
      expect(feeds.at(-1)?.body.players).toEqual(fuller.players);
    });

    it("says no goodbye for another page's feed when a following page closes", async () => {
      const { rig, server, a } = await twoPages();
      await run(rig, server, 30_000);
      const before = rig.calls.length;
      rig.relay.disconnected(a);
      await settle();
      expect(rig.calls.slice(before).filter((c) => c.url.endsWith("/goodbye"))).toEqual([]);
    });

    it("backs off, and starts no feed, for a 409 it can't follow", async () => {
      const rig = new Rig();
      const port = await rig.page();
      await rig.startFeed(port);
      await rig.tick(HEARTBEAT_MS);
      rig.call.answer(409, { movedTo: "../etc" });
      await settle();
      const asked = rig.calls.length;
      await rig.tick(2_000);
      expect(rig.calls.length).toBe(asked + 1);
      expect(rig.calls.at(-1)?.url).toMatch(/\/frames$/);
      expect(rig.calls.filter((c) => c.url.endsWith("/api/v1/espn/feeds"))).toHaveLength(1);
    });

    function say(rig: Rig, ...ports: Port[]): () => void {
      let n = 0;
      return () => {
        n += 1;
        for (const port of ports) rig.lines(port, [`TICK ${String(n)}`]);
      };
    }

    it("changes nothing when both tabs hear their rooms, or neither does", async () => {
      const live = await twoPages();
      await run(live.rig, live.server, 600_000, say(live.rig, live.a, live.b));
      expect(live.server.started).toBe(2);
      const paused = await twoPages();
      await run(paused.rig, paused.server, 600_000);
      expect(paused.server.started).toBe(2);
      const newest = [...paused.server.lines.keys()].at(-1);
      expect(paused.a.last).toMatchObject({ feedId: newest });
      expect(paused.b.last).toMatchObject({ feedId: newest });
    });

    it("moves the lead to the tab that hears its room when the newest tab's room is dead", async () => {
      const { rig, server, a, b } = await twoPages();
      // b leads but hears nothing (it still beats); a hears every tick.
      await run(rig, server, 600_000, say(rig, a));
      expect(server.started).toBe(3);
      const newest = [...server.lines.keys()].at(-1);
      expect(a.last).toMatchObject({ kind: "espnFeed", feedId: newest });
      expect(b.last).toMatchObject({ kind: "espnFeed", feedId: newest });
      // The dead tab follows a's feed and stays there: a's ticks reach it.
      expect(server.lines.get(newest as string)?.includes("TICK 100")).toBe(true);
    });

    it("asks a followed feed with the newest line heard, and only when one came", async () => {
      const rig = new Rig();
      const port = await rig.page();
      await rig.startFeed(port);
      await rig.tick(HEARTBEAT_MS);
      rig.call.answer(409, { movedTo: FEED_2 });
      await settle();
      expect(port.last).toEqual({ kind: "espnFeed", feedId: FEED_2, slot: 3 });
      const asked = rig.calls.length;
      // Lines are kept but cause no request of their own.
      rig.lines(port, ["A", "B"]);
      await rig.tick(2_000);
      expect(rig.calls).toHaveLength(asked);
      await rig.tick(HEARTBEAT_MS);
      expect(rig.calls).toHaveLength(asked + 1);
      expect(rig.call.body.lines).toEqual(["B"]);
      // The same answer again does not tell the page again.
      const told = port.told.length;
      rig.call.answer(409, { movedTo: FEED_2 });
      await settle();
      expect(port.told).toHaveLength(told);
      // Nothing heard since: an empty ask.
      await rig.tick(HEARTBEAT_MS);
      expect(rig.call.body.lines).toEqual([]);
    });

    it("counts takeovers afresh each time it follows, so a long draft never adds them up", async () => {
      const rig = new Rig({ maxRestarts: 1 });
      const port = await rig.page();
      await rig.startFeed(port);
      for (let i = 0; i < 4; i += 1) {
        await rig.tick(HEARTBEAT_MS);
        rig.call.answer(404, {});
        await settle();
        rig.call.answer(201, started(FEED_2));
        await settle();
        // Another tab leads again before this one's first batch is answered 200.
        await rig.tick(1);
        rig.call.answer(409, { movedTo: FEED });
        await settle();
        expect(port.told.some((m) => m.kind === "espnProblem")).toBe(false);
      }
    });
  });
});
