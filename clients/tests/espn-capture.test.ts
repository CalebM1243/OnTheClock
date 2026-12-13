import { describe, expect, it } from "vitest";

import {
  EspnCapture,
  READ_TIMEOUT_MS,
  type CapturePortLike,
  type CaptureWindow,
} from "../src/extension/espn-capture";
import { BATCH, type CaptureToWorker } from "../src/extension/espn-relay";
import { TAP_BACKLOG, TAP_LINES } from "../src/extension/espn-tap";
import { FakeTimers, settle } from "./helpers";

const PAGE = "https://fantasy.espn.com/football/draft?leagueId=77&seasonId=2027&teamId=4";
const ORIGIN = "https://fantasy.espn.com";
const FEED = `espn-${"0a".repeat(16)}`;
const LEAGUE = { id: 77, seasonId: 2027, members: [{ id: "{SWID}" }], teams: [] };
const PLAYERS = [{ id: 1, fullName: "A B", defaultPositionId: 2, proTeamId: 3 }];
const RANKINGS = {
  players: [
    { id: 1, player: { id: 1, fullName: "A B", draftRanksByRankType: { PPR: { rank: 7 } } } },
    {
      id: 2,
      player: {
        id: 2,
        fullName: "C D",
        defaultPositionId: 1,
        proTeamId: 8,
        outlooks: { text: "long" },
        draftRanksByRankType: { PPR: { rank: 3 }, STANDARD: { rank: 4 } },
      },
    },
  ],
};

class Port implements CapturePortLike {
  readonly said: CaptureToWorker[] = [];
  closed = false;
  breaks = false;
  private messageListener: ((message: unknown) => void) | null = null;
  private disconnectListener: (() => void) | null = null;
  postMessage(message: CaptureToWorker): void {
    if (this.breaks) throw new Error("gone");
    this.said.push(message);
  }
  disconnect(): void {
    this.closed = true;
  }
  onMessage(listener: (message: unknown) => void): void {
    this.messageListener = listener;
  }
  onDisconnect(listener: () => void): void {
    this.disconnectListener = listener;
  }
  send(message: unknown): void {
    this.messageListener?.(message);
  }
  drop(): void {
    this.disconnectListener?.();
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
  tap(lines: string[], backlog = false, source: unknown = this, origin = ORIGIN): void {
    const data = backlog ? { kind: TAP_LINES, lines, backlog } : { kind: TAP_LINES, lines };
    for (const listener of this.listeners)
      listener({ data, source, origin } as unknown as MessageEvent);
  }
}

interface Read {
  url: string;
  init: RequestInit;
}

class Rig {
  readonly timers = new FakeTimers();
  readonly win = new Win();
  readonly ports: Port[] = [];
  readonly reads: Read[] = [];
  answers: Record<
    string,
    () => Promise<{ ok: boolean; status: number; json(): Promise<unknown> }>
  > = {};
  changes = 0;
  invalidated = false;
  readonly capture: EspnCapture;

  constructor(href = PAGE) {
    this.win.location.href = href;
    this.answers = {
      league: () => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(LEAGUE) }),
      players: () =>
        Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(PLAYERS) }),
      rankings: () =>
        Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(RANKINGS) }),
    };
    this.capture = new EspnCapture({
      window: this.win,
      fetch: (url, init) => {
        this.reads.push({ url, init });
        const answer = url.includes("/leaguedefaults/")
          ? this.answers.rankings
          : url.includes("/players")
            ? this.answers.players
            : this.answers.league;
        if (answer === undefined) throw new Error("no answer");
        return answer();
      },
      connect: () => {
        if (this.invalidated) throw new Error("Extension context invalidated.");
        const port = new Port();
        this.ports.push(port);
        return port;
      },
      setTimeout: (callback, ms) => this.timers.set(callback, ms),
      clearTimeout: (handle) => this.timers.clear(handle),
      onChange: () => (this.changes += 1),
    });
  }

  get port(): Port {
    const port = this.ports.at(-1);
    if (port === undefined) throw new Error("no port");
    return port;
  }

  async tick(ms: number): Promise<void> {
    this.timers.advance(ms);
    await settle();
  }
}

describe("EspnCapture", () => {
  it("does nothing outside a draft room", () => {
    const rig = new Rig("https://fantasy.espn.com/football/team?leagueId=77");
    rig.capture.begin();
    expect(rig.capture.room).toBeNull();
    expect(rig.ports).toHaveLength(0);
    expect(rig.reads).toHaveLength(0);
  });

  it("reads the league with ESPN's login and hands it to the worker, trimmed", async () => {
    const rig = new Rig();
    rig.capture.begin();
    await settle();
    expect(rig.win.posted).toEqual([{ kind: TAP_BACKLOG }]);
    expect(rig.reads.map((r) => r.init.credentials)).toEqual(["include", "include", "include"]);
    expect(rig.reads[1]?.init.headers).toHaveProperty("X-Fantasy-Filter");
    expect(rig.reads[2]?.url).toContain("/seasons/2027/segments/0/leaguedefaults/3?");
    expect(rig.reads[2]?.init.headers).toHaveProperty("X-Fantasy-Filter");
    const start = rig.port.said[0];
    expect(start).toMatchObject({
      kind: "espnStart",
      room: { leagueId: "77", season: "2027", teamId: 4 },
      players: [
        { ...PLAYERS[0], draftRanks: { PPR: 7 } },
        {
          id: 2,
          fullName: "C D",
          defaultPositionId: 1,
          proTeamId: 8,
          draftRanks: { PPR: 3, STANDARD: 4 },
        },
      ],
    });
    expect(JSON.stringify(start)).not.toContain("outlooks");
    expect(JSON.stringify(start)).not.toContain("SWID");
  });

  it("passes on the backlog, then live lines, and nothing from elsewhere", async () => {
    const rig = new Rig();
    rig.capture.begin();
    await settle();
    rig.win.tap(["SELECTING 1 1"]); // live, before the backlog: it is in the backlog
    rig.win.tap(["SELECTED 9 9 9"], true, {}); // not this page
    rig.win.tap(["SELECTED 9 9 9"], true, rig.win, "https://evil.test");
    rig.win.tap(["SELECTING 1 1", "SELECTED 1 2 3"], true);
    rig.win.tap(["SELECTED 8 8 8"], true); // a second backlog: someone else's
    rig.win.tap(["CLOCK 2 1 2"]);
    for (const listener of rig.win.listeners)
      listener({ data: "x", source: rig.win, origin: ORIGIN } as unknown as MessageEvent);
    await rig.tick(250);
    expect(rig.port.lines()).toEqual(["SELECTING 1 1", "SELECTED 1 2 3", "CLOCK 2 1 2"]);
    expect(rig.capture.heardLines).toBe(3);
  });

  it("filters what it is posted again, whoever posted it", async () => {
    const rig = new Rig();
    rig.capture.begin();
    rig.win.tap(
      ["TOKEN {SWID} 1", "SELECTED 1 2 3 {SWID}", "JOINED 1 {SWID}\nCLOCK 1 1 1", "x"],
      true,
    );
    await rig.tick(250);
    expect(rig.port.lines()).toEqual(["SELECTED 1 2 3", "CLOCK 1 1 1"]);
  });

  it("sends lines in batches the worker accepts", async () => {
    const rig = new Rig();
    rig.capture.begin();
    rig.win.tap(
      Array.from({ length: BATCH * 2 + 1 }, (_, i) => `SELECTING ${i} 1`),
      true,
    );
    await rig.tick(250);
    const batches = rig.port.said.filter((m) => m.kind === "espnLines");
    expect(batches.map((m) => (m.kind === "espnLines" ? m.lines.length : 0))).toEqual([
      BATCH,
      BATCH,
      1,
    ]);
  });

  it("shows the feed and team the worker reports, and its problems", async () => {
    const rig = new Rig();
    rig.capture.begin();
    await settle();
    rig.port.send({ kind: "espnProblem", detail: "x".repeat(500), fatal: false });
    expect(rig.capture.problem?.detail).toHaveLength(200);
    rig.port.send({ kind: "espnFeed", feedId: FEED, slot: 3 });
    expect(rig.capture.feedId).toBe(FEED);
    expect(rig.capture.slot).toBe(3);
    expect(rig.capture.problem).toBeNull();
    rig.port.send({ kind: "espnFeed", feedId: FEED, slot: "3" });
    expect(rig.capture.slot).toBeNull();
    rig.port.send(null);
    rig.port.send({ kind: "other" });
    expect(rig.changes).toBe(3);
  });

  it("says so when the league can't be read, after a few tries", async () => {
    const rig = new Rig();
    rig.answers.league = () => Promise.reject(new Error("network"));
    rig.capture.begin();
    await settle();
    expect(rig.reads).toHaveLength(3);
    expect(rig.capture.problem).toMatchObject({ fatal: true });
    expect(rig.capture.problem?.detail).toContain("signed in to ESPN");
    expect(rig.port.said).toEqual([]);
  });

  it("stops trying at once when ESPN refuses", async () => {
    const rig = new Rig();
    rig.answers.league = () =>
      Promise.resolve({ ok: false, status: 401, json: () => Promise.resolve({}) });
    rig.capture.begin();
    await settle();
    expect(rig.reads).toHaveLength(1);
    expect(rig.capture.problem).not.toBeNull();
  });

  it("gives up on a read that never answers", async () => {
    const rig = new Rig();
    rig.answers.league = () => new Promise(() => undefined);
    rig.capture.begin();
    await settle();
    const first = rig.reads[0]?.init.signal;
    await rig.tick(READ_TIMEOUT_MS);
    expect(first?.aborted).toBe(true);
  });

  it("goes on without ESPN's player list", async () => {
    const rig = new Rig();
    rig.answers.players = () =>
      Promise.resolve({ ok: false, status: 500, json: () => Promise.resolve({}) });
    rig.capture.begin();
    await settle();
    expect(rig.port.said[0]).toMatchObject({ kind: "espnStart" });
    const start = rig.port.said[0];
    expect(start?.kind === "espnStart" ? start.players.map((p) => p.id) : null).toEqual([1, 2]);
  });

  it("goes on without ESPN's rankings", async () => {
    const rig = new Rig();
    rig.answers.rankings = () => Promise.reject(new Error("network"));
    rig.capture.begin();
    await settle();
    expect(rig.port.said[0]).toMatchObject({ kind: "espnStart", players: PLAYERS });
  });

  it("reconnects to a restarted worker and sends everything again", async () => {
    const rig = new Rig();
    rig.capture.begin();
    rig.win.tap(["SELECTED 1 2 3"], true);
    await rig.tick(250);
    const first = rig.port;
    first.drop();
    first.send({ kind: "espnFeed", feedId: FEED, slot: 1 }); // the old port: ignored
    expect(rig.capture.feedId).toBeNull();
    await rig.tick(1000);
    expect(rig.ports).toHaveLength(2);
    await rig.tick(250);
    expect(rig.port.said.map((m) => m.kind)).toEqual(["espnStart", "espnLines"]);
    expect(rig.port.lines()).toEqual(["SELECTED 1 2 3"]);
  });

  it("reconnects slower each time, then asks for a reload", async () => {
    const rig = new Rig();
    rig.capture.begin();
    await settle();
    for (let i = 0; i < 10; i += 1) {
      rig.port.drop();
      await rig.tick(30_000);
    }
    expect(rig.ports).toHaveLength(11);
    rig.port.drop();
    await rig.tick(60_000);
    expect(rig.ports).toHaveLength(11);
    expect(rig.capture.problem?.detail).toContain("reload");
  });

  it("treats a port that breaks on send as lost", async () => {
    const rig = new Rig();
    rig.capture.begin();
    rig.port.breaks = true;
    rig.win.tap(["SELECTED 1 2 3"], true);
    await rig.tick(250);
    await rig.tick(1000);
    expect(rig.ports).toHaveLength(2);
    await rig.tick(250);
    expect(rig.port.lines()).toEqual(["SELECTED 1 2 3"]);
  });

  it("asks for a reload when the extension was updated under the page", async () => {
    const rig = new Rig();
    rig.invalidated = true;
    rig.capture.begin();
    await settle();
    expect(rig.capture.problem?.detail).toContain("reload");
  });

  it("stops everything", async () => {
    const rig = new Rig();
    rig.capture.begin();
    rig.win.tap(["SELECTED 1 2 3"], true);
    rig.capture.stop();
    await rig.tick(60_000);
    expect(rig.port.closed).toBe(true);
    expect(rig.port.said).toEqual([]);
    rig.win.tap(["CLOCK 1 1 1"]);
    expect(rig.capture.heardLines).toBe(1);
    rig.capture.stop();
  });
});
