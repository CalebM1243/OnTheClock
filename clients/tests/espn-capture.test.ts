import { describe, expect, it } from "vitest";

import {
  EspnCapture,
  HISTORY_BUDGET_MS,
  LEAGUE_GAP_MS,
  LEAGUE_RETRY_MS,
  NOT_ANSWERING,
  SIGN_IN_PROBLEM,
  UNKNOWN_LEAGUE,
  MAX_REREADS,
  READ_TIMEOUT_MS,
  REREAD_EVERY_MS,
  REREAD_FIRST_MS,
  TURN_HOLD_MS,
  type CapturePortLike,
  type CaptureWindow,
} from "../src/extension/espn-capture";
import { BATCH, type CaptureToWorker } from "../src/extension/espn-relay";
import { TAP_BACKLOG, TAP_LINES, TAP_SOCKET } from "../src/extension/espn-tap";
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

/** A stand-in SHA-256: the text's char codes summed, as 64 hex digits. */
function fakeDigest(text: string): string {
  let sum = 0;
  for (const ch of text) sum = (sum * 31 + ch.charCodeAt(0)) >>> 0;
  return sum.toString(16).padStart(8, "0").repeat(8);
}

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
  private readonly others = new Map<string, () => void>();
  addEventListener(type: "message", listener: (event: MessageEvent) => void): void;
  addEventListener(type: "online" | "visibilitychange", listener: () => void): void;
  addEventListener(type: string, listener: (event: MessageEvent) => void): void {
    if (type === "message") this.listeners.push(listener);
    else this.others.set(type, listener as unknown as () => void);
  }
  fire(type: "online" | "visibilitychange"): void {
    this.others.get(type)?.();
  }
  postMessage(message: unknown): void {
    this.posted.push(message);
  }
  socket(open: boolean): void {
    const data = { kind: TAP_SOCKET, open };
    for (const listener of this.listeners)
      listener({ data, source: this, origin: ORIGIN } as unknown as MessageEvent);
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
  isHidden = false;
  clock = 0;
  /** Reads whose URL has this in it never answer; they fail when aborted. */
  hangs: string | null = null;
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
        if (this.hangs !== null && url.includes(this.hangs)) {
          return new Promise((_, reject) => {
            init.signal?.addEventListener("abort", () => reject(new Error("aborted")));
          });
        }
        const past = Object.keys(this.answers).find(
          (key) => key.startsWith("/") && url.includes(key),
        );
        const answer =
          past !== undefined
            ? this.answers[past]
            : url.includes("/leaguedefaults/")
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
      hidden: () => this.isHidden,
      digest: (text) => Promise.resolve(fakeDigest(text)),
      now: () => this.timers.time + this.clock,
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

  it("passes a pick or a bid on at once, and holds the rest for a batch", async () => {
    const rig = new Rig();
    rig.capture.begin();
    await settle();
    rig.win.tap([], true);
    await rig.tick(250);
    rig.win.tap(["CLOCK 1 1 1"]);
    expect(rig.port.lines()).toEqual([]);
    rig.win.tap(["SELECTED 1 2 3"]); // no time passes
    expect(rig.port.lines()).toEqual(["CLOCK 1 1 1", "SELECTED 1 2 3"]);
    rig.win.tap(["BID 1 2 3 4 5"]);
    expect(rig.port.lines()).toContain("BID 1 2 3 4 5");
    await rig.tick(250); // the batch that was waiting is not sent twice
    expect(rig.port.lines()).toHaveLength(3);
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

  it("adopts the feed another tab leads with, keeping its own slot when none is named", async () => {
    const rig = new Rig();
    rig.capture.begin();
    await settle();
    rig.port.send({ kind: "espnFeed", feedId: FEED, slot: 3 });
    const other = `espn-${"0b".repeat(16)}`;
    const before = rig.changes;
    rig.capture.adopt(other, null);
    expect(rig.capture.feedId).toBe(other);
    expect(rig.capture.slot).toBe(3);
    rig.capture.adopt(FEED, 5);
    expect(rig.capture.slot).toBe(5);
    expect(rig.changes).toBe(before + 2);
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

  const answerWith = (status: number, headers?: Record<string, string>) => () =>
    Promise.resolve({
      ok: status === 200,
      status,
      headers: { get: (name: string) => headers?.[name] ?? null },
      json: () => Promise.resolve(status === 200 ? LEAGUE : {}),
    });
  const leagueReads = (rig: Rig) => rig.reads.filter((r) => r.url.includes("/leagues/")).length;

  it("waits between tries and starts once ESPN answers, with the lines heard meanwhile", async () => {
    const rig = new Rig();
    const good = rig.answers.league;
    rig.answers.league = () => Promise.reject(new Error("network"));
    rig.capture.begin();
    rig.win.tap([], true);
    rig.win.tap(["SELECTED 1 2 3"]);
    await settle();
    expect(leagueReads(rig)).toBe(1);
    await rig.tick(LEAGUE_RETRY_MS[0]);
    expect(leagueReads(rig)).toBe(2);
    rig.answers.league = good!;
    await rig.tick(LEAGUE_RETRY_MS[1]);
    expect(rig.port.said.some((m) => m.kind === "espnStart")).toBe(true);
    expect(rig.port.lines()).toEqual(["SELECTED 1 2 3"]);
    expect(rig.capture.problem).toBeNull();
  });

  it("keeps asking a failing ESPN, slowly, and says so", async () => {
    const rig = new Rig();
    rig.answers.league = answerWith(503);
    rig.capture.begin();
    await settle();
    for (let second = 0; second < 300; second += 1) await rig.tick(1_000);
    expect(leagueReads(rig)).toBeLessThanOrEqual(10);
    expect(rig.capture.problem).toEqual({ detail: NOT_ANSWERING, fatal: false });
    rig.answers.league = answerWith(200);
    await rig.tick(REREAD_EVERY_MS);
    expect(rig.port.said.some((m) => m.kind === "espnStart")).toBe(true);
    expect(rig.capture.problem).toBeNull();
  });

  it("waits as long as a 429 asks", async () => {
    const rig = new Rig();
    rig.answers.league = answerWith(429, { "Retry-After": "30" });
    rig.capture.begin();
    await settle();
    await rig.tick(29_000);
    expect(leagueReads(rig)).toBe(1);
    await rig.tick(1_000);
    expect(leagueReads(rig)).toBe(2);
  });

  it("reads again when a signed-out person comes back to the page, at most every 10 s", async () => {
    const rig = new Rig();
    rig.answers.league = answerWith(401);
    rig.capture.begin();
    await settle();
    expect(leagueReads(rig)).toBe(1);
    expect(rig.capture.problem).toEqual({ detail: SIGN_IN_PROBLEM, fatal: true });
    await rig.tick(10 * 60_000);
    expect(leagueReads(rig)).toBe(1);
    rig.isHidden = true;
    rig.win.fire("visibilitychange");
    await settle();
    expect(leagueReads(rig)).toBe(1);
    rig.isHidden = false;
    rig.win.fire("visibilitychange");
    await settle();
    expect(leagueReads(rig)).toBe(2);
    rig.win.fire("online");
    rig.win.fire("visibilitychange");
    await settle();
    expect(leagueReads(rig)).toBe(2);
    // Asked for too soon: the read waits until 10 s have passed since the last one.
    rig.answers.league = answerWith(200);
    await rig.tick(LEAGUE_GAP_MS - 1);
    expect(leagueReads(rig)).toBe(2);
    await rig.tick(1);
    expect(rig.port.said.some((m) => m.kind === "espnStart")).toBe(true);
    expect(rig.capture.problem).toBeNull();
  });

  it("reads a league ESPN doesn't know once", async () => {
    const rig = new Rig();
    rig.answers.league = answerWith(404);
    rig.capture.begin();
    await settle();
    await rig.tick(10 * 60_000);
    rig.win.fire("online");
    await settle();
    expect(leagueReads(rig)).toBe(1);
    expect(rig.capture.problem).toEqual({ detail: UNKNOWN_LEAGUE, fatal: true });
  });

  it("stops waiting once the page is done with", async () => {
    const rig = new Rig();
    rig.answers.league = answerWith(503);
    rig.capture.begin();
    await settle();
    rig.capture.stop();
    await rig.tick(10 * 60_000);
    expect(leagueReads(rig)).toBe(1);
  });

  it("stops asking once the extension was updated under the page", async () => {
    const rig = new Rig();
    rig.answers.league = answerWith(503);
    rig.capture.begin();
    await settle();
    rig.invalidated = true;
    rig.port.drop();
    await rig.tick(1_000);
    const reads = leagueReads(rig);
    await rig.tick(10 * 60_000);
    expect(leagueReads(rig)).toBe(reads);
    expect(rig.capture.problem?.detail).toContain("reload");
  });

  it("keeps connecting to an idle worker while the league isn't read yet", async () => {
    const rig = new Rig();
    rig.answers.league = answerWith(503);
    rig.capture.begin();
    await settle();
    for (let drop = 0; drop < 15; drop += 1) {
      rig.port.drop();
      await rig.tick(30_000);
    }
    expect(rig.capture.problem?.detail).toBe(NOT_ANSWERING);
    rig.answers.league = answerWith(200);
    await rig.tick(REREAD_EVERY_MS);
    expect(rig.port.said.some((m) => m.kind === "espnStart")).toBe(true);
  });

  it("leaves a stopped worker alone once the draft is over, until a pick", async () => {
    const rig = new Rig();
    rig.capture.begin();
    rig.win.tap([], true);
    await settle();
    rig.win.tap(["SELECTED 1 2 3"]);
    rig.port.send({ kind: "espnFeed", feedId: FEED, slot: 3 });
    rig.port.send({ kind: "espnFinished" });
    rig.port.drop();
    await rig.tick(10 * 60_000);
    rig.win.tap(["CLOCK 1 0"]);
    await rig.tick(1_000);
    expect(rig.ports).toHaveLength(1);
    rig.win.tap(["SELECTED 2 3 4"]);
    await settle();
    expect(rig.ports).toHaveLength(2);
    expect(rig.port.said[0]).toMatchObject({ kind: "espnStart" });
    expect(rig.port.lines()).toEqual(["SELECTED 1 2 3", "CLOCK 1 0", "SELECTED 2 3 4"]);
  });

  it("stops trying at once when ESPN refuses", async () => {
    const rig = new Rig();
    rig.answers.league = answerWith(401);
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

  describe("past seasons", () => {
    const GUID = "{0D5F0A11-1111-2222-3333-444455556666}";
    const json = (body: unknown) => () =>
      Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(body) });
    const failing = () =>
      Promise.resolve({ ok: false, status: 500, json: () => Promise.resolve({}) });
    const team = { id: 3, name: "T", owners: [GUID], primaryOwner: GUID };
    const pastLeague = {
      id: 77,
      seasonId: 2026,
      members: [{ id: GUID }],
      teams: [team],
      draftDetail: {
        drafted: true,
        picks: [
          { overallPickNumber: 1, teamId: 3, playerId: 9, memberId: GUID, autoDraftTypeId: 0 },
        ],
      },
    };
    const pastPlayers = [
      { id: 9, fullName: "Nine" },
      { id: 10, fullName: "Undrafted" },
    ];

    function rigWithPast(): Rig {
      const rig = new Rig();
      const league = {
        ...LEAGUE,
        teams: [team],
        status: { previousSeasons: [2023, 2026, 2024, 2025, 2031] },
      };
      rig.answers.league = json(league);
      rig.answers["/seasons/2026/segments"] = json(pastLeague);
      rig.answers["/seasons/2026/players"] = json(pastPlayers);
      rig.answers["/seasons/2025/segments"] = failing;
      rig.answers["/seasons/2024/segments"] = json({ ...pastLeague, draftDetail: { picks: [] } });
      return rig;
    }

    function rigWithThreeSeasons(): Rig {
      const rig = rigWithPast();
      for (const season of ["2025", "2024"]) {
        rig.answers[`/seasons/${season}/segments`] = json(pastLeague);
        rig.answers[`/seasons/${season}/players`] = json(pastPlayers);
      }
      return rig;
    }

    function started(rig: Rig): Extract<CaptureToWorker, { kind: "espnStart" }> {
      const start = rig.port.said[0];
      if (start?.kind !== "espnStart") throw new Error("no start");
      return start;
    }

    it("reads the last three, newest first, and sends what it could read", async () => {
      const rig = rigWithPast();
      rig.capture.begin();
      await settle();
      const start = started(rig);
      expect(start.history).toHaveLength(1);
      const [season] = start.history ?? [];
      expect(season).toMatchObject({ season: "2026", players: [{ id: 9, fullName: "Nine" }] });
      // The failing season was tried once; 2023 and 2031 were never asked for.
      const asked = rig.reads.map((r) => r.url).filter((u) => !u.includes("/2027/"));
      expect(asked.filter((u) => u.includes("/2025/"))).toHaveLength(1);
      expect(asked.some((u) => u.includes("/2023/") || u.includes("/2031/"))).toBe(false);
      // The drafted players were asked for by id.
      const players = rig.reads.find((r) => r.url.includes("/2026/players"));
      expect(players?.init.headers).toEqual({ "X-Fantasy-Filter": '{"filterIds":{"value":[9]}}' });
    });

    it("names owners by key and never sends an ESPN account id", async () => {
      const rig = rigWithPast();
      rig.capture.begin();
      await settle();
      const start = started(rig);
      const teams = (start.league.teams ?? []) as Record<string, unknown>[];
      const pastTeams = ((start.history?.[0]?.league as Record<string, unknown>).teams ??
        []) as Record<string, unknown>[];
      expect(teams[0]?.ownerKey).toMatch(/^[0-9a-f]{32}$/);
      // The same person in both seasons: the same key.
      expect(pastTeams[0]?.ownerKey).toBe(teams[0]?.ownerKey);
      const sent = JSON.stringify(start);
      expect(sent).not.toContain("0D5F0A11");
      expect(sent).not.toContain("memberId");
      expect(sent).toContain('"autoDraftTypeId":0');
    });

    it("keeps a season whose players can't be read, without their names", async () => {
      const rig = rigWithThreeSeasons();
      rig.answers["/seasons/2026/players"] = () => Promise.reject(new Error("slow"));
      rig.capture.begin();
      await settle();
      const start = started(rig);
      expect(start.history?.map((h) => h.season)).toEqual(["2026", "2025", "2024"]);
      expect(start.history?.[0]).toMatchObject({ season: "2026", players: [] });
    });

    it("reads the seasons side by side, each cut to the budget", async () => {
      const rig = rigWithThreeSeasons();
      rig.hangs = "/seasons/2026/"; // the newest past season never answers
      rig.capture.begin();
      await settle();
      expect(rig.port.said).toHaveLength(0); // still waiting on 2026
      // The older seasons did not wait for it.
      for (const season of ["2025", "2024"]) {
        expect(rig.reads.some((r) => r.url.includes(`/seasons/${season}/players`))).toBe(true);
      }
      await rig.tick(HISTORY_BUDGET_MS - 1);
      expect(rig.port.said).toHaveLength(0);
      await rig.tick(1); // the budget is spent: 2026's read is cut off there
      await settle();
      const start = started(rig);
      expect(start.history?.map((h) => h.season)).toEqual(["2025", "2024"]);
      expect(rig.reads.filter((r) => r.url.includes("/seasons/2026/"))).toHaveLength(1);
    });

    it("starts the feed at the budget without a season that never answers", async () => {
      const rig = rigWithThreeSeasons();
      rig.hangs = "/seasons/2025/";
      rig.capture.begin();
      await settle();
      expect(rig.port.said).toHaveLength(0); // waiting on 2025
      await rig.tick(HISTORY_BUDGET_MS);
      await settle();
      expect(started(rig).history?.map((h) => h.season)).toEqual(["2026", "2024"]);
    });

    it("sends no history for a league in its first season", async () => {
      const rig = new Rig();
      rig.capture.begin();
      await settle();
      expect(started(rig).history).toEqual([]);
    });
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
    rig.win.tap(["CLOCK 1 2 3"], true); // waiting for its batch
    rig.capture.stop();
    await rig.tick(60_000);
    expect(rig.port.closed).toBe(true);
    expect(rig.port.said).toEqual([]);
    rig.win.tap(["CLOCK 1 1 1"]);
    expect(rig.capture.heardLines).toBe(1);
    rig.capture.stop();
  });
});

describe("EspnCapture: ESPN's list or ranking can't be read at first", () => {
  type Answer = Rig["answers"][string];
  const failing: Answer = () =>
    Promise.resolve({ ok: false, status: 500, json: () => Promise.resolve({}) });
  const empty =
    (body: unknown): Answer =>
    () =>
      Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(body) });
  const starts = (rig: Rig) => rig.port.said.flatMap((m) => (m.kind === "espnStart" ? [m] : []));
  const ids = (rig: Rig) =>
    starts(rig)
      .at(-1)
      ?.players.map((p) => p.id);
  const asked = (rig: Rig, part: string) => rig.reads.filter((r) => r.url.includes(part)).length;
  const LIST = "Still reading ESPN's player list. Suggestions may be off.";
  const RANKING = "Still reading ESPN's ranking. The odds are less accurate until then.";

  it.each([
    ["list", "players", LIST],
    ["ranking", "rankings", RANKING],
  ])("starts without the %s, then again once it is read", async (_name, key, said) => {
    const rig = new Rig();
    const working = rig.answers[key]!;
    rig.answers[key] = failing;
    rig.capture.begin();
    await settle();
    expect(starts(rig)).toHaveLength(1);
    expect(rig.capture.notice).toBe(said);

    rig.answers[key] = working;
    const before = rig.reads.length;
    await rig.tick(REREAD_FIRST_MS[0] - 1);
    expect(rig.reads).toHaveLength(before);
    await rig.tick(1);
    expect(rig.reads).toHaveLength(before + 1); // only the missing one
    expect(starts(rig)).toHaveLength(2);
    expect(starts(rig)[1]?.players).toMatchObject([{ id: 1, draftRanks: { PPR: 7 } }, { id: 2 }]);
    expect(rig.capture.notice).toBeNull();
    await rig.tick(REREAD_EVERY_MS * MAX_REREADS);
    expect(rig.reads).toHaveLength(before + 1);
  });

  it("counts an empty answer as not read", async () => {
    const rig = new Rig();
    rig.answers.players = empty([]);
    rig.answers.rankings = empty({ players: [] });
    rig.capture.begin();
    await settle();
    expect(rig.capture.notice).toBe(LIST);
    await rig.tick(REREAD_FIRST_MS[0]);
    expect(starts(rig)).toHaveLength(1);
    expect(asked(rig, "players_wl")).toBe(2);
    expect(asked(rig, "leaguedefaults")).toBe(2);
  });

  it("starts again at most twice when each arrives on its own", async () => {
    const rig = new Rig();
    const { players, rankings } = rig.answers;
    rig.answers.players = failing;
    rig.answers.rankings = failing;
    rig.capture.begin();
    await settle();
    rig.answers.players = players!;
    await rig.tick(REREAD_FIRST_MS[0]);
    expect(ids(rig)).toEqual([1]);
    expect(rig.capture.notice).toBe(RANKING);
    rig.answers.rankings = rankings!;
    await rig.tick(REREAD_FIRST_MS[1]);
    expect(ids(rig)).toEqual([1, 2]);
    await rig.tick(REREAD_EVERY_MS * MAX_REREADS);
    expect(starts(rig)).toHaveLength(3);
  });

  it("gives up after a set number of tries when both keep failing", async () => {
    const rig = new Rig();
    rig.answers.players = failing;
    rig.answers.rankings = failing;
    rig.capture.begin();
    await settle();
    const first = asked(rig, "players_wl");
    for (let i = 0; i < MAX_REREADS + 5; i += 1) await rig.tick(REREAD_EVERY_MS);
    expect(asked(rig, "players_wl")).toBe(first + MAX_REREADS);
    expect(starts(rig)).toHaveLength(1);
    expect(rig.capture.notice).toBe(
      "ESPN's player list could not be read. Reload this page to try again.",
    );
  });

  it("has one request in flight at a time", async () => {
    const rig = new Rig();
    rig.answers.players = failing;
    rig.answers.rankings = failing;
    rig.capture.begin();
    await settle();
    rig.hangs = "players_wl";
    const before = rig.reads.length;
    await rig.tick(REREAD_FIRST_MS[0]);
    await rig.tick(READ_TIMEOUT_MS - 1);
    expect(rig.reads).toHaveLength(before + 1);
    await rig.tick(1); // given up: now the ranking is asked for
    expect(rig.reads).toHaveLength(before + 2);
  });

  it("stops when the page closes, between tries or during one", async () => {
    for (const hang of [false, true]) {
      const rig = new Rig();
      const working = rig.answers.players!;
      rig.answers.players = failing;
      rig.capture.begin();
      await settle();
      rig.answers.players = working;
      if (hang) {
        rig.hangs = "players_wl";
        await rig.tick(REREAD_FIRST_MS[0]);
      }
      const before = rig.reads.length;
      rig.capture.stop();
      await rig.tick(REREAD_EVERY_MS * MAX_REREADS);
      expect(rig.reads).toHaveLength(before);
      expect(rig.ports[0]?.said.filter((m) => m.kind === "espnStart")).toHaveLength(1);
    }
  });

  it("asks every minute after the first three tries", async () => {
    const rig = new Rig();
    rig.answers.players = failing;
    rig.capture.begin();
    await settle();
    for (const ms of REREAD_FIRST_MS) await rig.tick(ms);
    const before = rig.reads.length;
    await rig.tick(REREAD_EVERY_MS - 1);
    expect(rig.reads).toHaveLength(before);
    await rig.tick(1);
    expect(rig.reads).toHaveLength(before + 1);
  });

  it("names the ranking when only that could never be read", async () => {
    const rig = new Rig();
    rig.answers.rankings = failing;
    rig.capture.begin();
    await settle();
    for (let i = 0; i < MAX_REREADS; i += 1) await rig.tick(REREAD_EVERY_MS);
    expect(rig.capture.notice).toBe(
      "ESPN's ranking could not be read. Reload this page to try again.",
    );
  });

  it("asks nothing more when the page closes during the list request", async () => {
    const rig = new Rig();
    rig.answers.players = failing;
    rig.answers.rankings = failing;
    rig.capture.begin();
    await settle();
    rig.hangs = "players_wl";
    await rig.tick(REREAD_FIRST_MS[0]);
    const before = rig.reads.length;
    rig.capture.stop();
    await rig.tick(READ_TIMEOUT_MS);
    expect(rig.reads).toHaveLength(before);
  });

  async function held(rig: Rig): Promise<void> {
    const working = rig.answers.players!;
    rig.answers.players = failing;
    rig.capture.begin();
    await settle();
    rig.answers.players = working;
    rig.win.tap(["SELECTING 3 90000"], true);
    await rig.tick(REREAD_FIRST_MS[0] - 1000);
    rig.win.tap(["SELECTING 4 90000"]);
    await rig.tick(1000);
  }

  it("keeps saying so while the new start is held", async () => {
    const rig = new Rig();
    await held(rig);
    expect(rig.capture.notice).toBe(LIST);
  });

  it("drops a held start when the page closes", async () => {
    const rig = new Rig();
    await held(rig);
    rig.capture.stop();
    await rig.tick(TURN_HOLD_MS);
    expect(starts(rig)).toHaveLength(1);
  });

  it("stops holding once another team is on the clock", async () => {
    const rig = new Rig();
    await held(rig);
    rig.win.tap(["SELECTING 5 90000"]);
    await rig.tick(TURN_HOLD_MS - 1000);
    expect(starts(rig)).toHaveLength(2);
  });

  it("goes back to the start that worked when a fuller one is refused", async () => {
    const rig = new Rig();
    const working = rig.answers.players!;
    rig.answers.players = failing;
    rig.answers.rankings = failing;
    rig.capture.begin();
    await settle();
    rig.port.send({ kind: "espnFeed", feedId: FEED, slot: 3 });
    rig.answers.players = working;
    await rig.tick(REREAD_FIRST_MS[0]);
    rig.port.send({ kind: "espnRefused" });
    expect(rig.capture.notice).toBe(
      "ESPN's player list could not be used. Suggestions may be off.",
    );
    const reads = rig.reads.length;
    await rig.tick(REREAD_EVERY_MS * MAX_REREADS);
    expect(rig.reads).toHaveLength(reads);
    rig.port.drop();
    await rig.tick(1000);
    expect(ids(rig)).toEqual([]); // a restarted worker is told the one that worked
  });

  it("does not start again just after our own turn starts", async () => {
    const rig = new Rig();
    const working = rig.answers.players!;
    rig.answers.players = failing;
    rig.capture.begin();
    await settle();
    rig.answers.players = working;
    rig.win.tap(["SELECTING 3 90000"], true);
    await rig.tick(REREAD_FIRST_MS[0] - 1000);
    rig.win.tap(["SELECTING 4 90000"]); // team 4 is ours
    await rig.tick(1000);
    expect(starts(rig)).toHaveLength(1);
    await rig.tick(TURN_HOLD_MS - 1000 - 1);
    expect(starts(rig)).toHaveLength(1);
    await rig.tick(1);
    expect(starts(rig)).toHaveLength(2);
  });
});

describe("the draft room's socket closes and the tab stays (#1696)", () => {
  async function started(): Promise<Rig> {
    const rig = new Rig();
    rig.capture.begin();
    await settle();
    rig.win.tap([], true);
    return rig;
  }
  const quiet = (rig: Rig) => rig.port.said.filter((m) => m.kind === "espnQuiet").length;

  it("tells the worker after five seconds with no new socket, once", async () => {
    const rig = await started();
    rig.win.socket(false);
    await rig.tick(4_999);
    rig.win.socket(false); // a try that failed does not put it off
    expect(quiet(rig)).toBe(0);
    await rig.tick(1);
    rig.win.socket(false);
    await rig.tick(60_000);
    expect(quiet(rig)).toBe(1);
  });

  it("says nothing when a new socket opens in time", async () => {
    const rig = await started();
    rig.win.socket(false);
    await rig.tick(3_000);
    rig.win.socket(true);
    await rig.tick(60_000);
    expect(quiet(rig)).toBe(0);
  });

  it("says nothing when the draft has ended", async () => {
    const rig = await started();
    rig.port.send({ kind: "espnFinished" });
    rig.win.socket(false);
    await rig.tick(60_000);
    expect(quiet(rig)).toBe(0);
  });

  it("says it again to a worker that was stopped", async () => {
    const rig = await started();
    rig.win.socket(false);
    await rig.tick(5_000);
    rig.port.drop();
    await rig.tick(1_000);
    expect(rig.ports).toHaveLength(2);
    expect(quiet(rig)).toBe(1);
  });
});
