/**
 * The ESPN draft page's content script logic: read the league with the person's own
 * ESPN login, hear the draft room's lines from the page script (`espn-tap.ts`), and
 * hand both to the background worker, which talks to our server.
 *
 * It reads the page's address, ESPN's read API (as the page itself does, with the
 * page's cookies; nothing here can read the cookies themselves) and the tap's
 * messages. It writes nothing to the page itself; when something is wrong before the
 * panel exists, `espn-content.ts` shows one small notice (text only).
 */
import {
  draftedIds,
  draftRoomFromUrl,
  forwardable,
  isUrgent,
  leagueForServer,
  leagueUrl,
  ownerKeys,
  pastLeagueUrl,
  pastPlayersFilter,
  pastPlayersUrl,
  pastSeasonForServer,
  pastSeasons,
  playersForServer,
  playersUrl,
  rankingsFrom,
  rankingsUrl,
  rankingsFilter,
  webDigest,
  type Digest,
  type DraftRoom,
} from "../core/espn";
import { BATCH, MAX_LINES, type CaptureToWorker, type WorkerToCapture } from "./espn-relay";
import { TAP_BACKLOG, TAP_LINES, TAP_SOCKET } from "./espn-tap";

export interface CaptureWindow {
  readonly location: { readonly href: string; readonly origin: string };
  addEventListener(type: "message", listener: (event: MessageEvent) => void): void;
  /** `online` is the window's own; `visibilitychange` bubbles up to it. */
  addEventListener(type: "online" | "visibilitychange", listener: () => void): void;
  postMessage(message: unknown, origin: string): void;
}

export interface CapturePortLike {
  postMessage(message: CaptureToWorker): void;
  disconnect(): void;
  onMessage(listener: (message: unknown) => void): void;
  onDisconnect(listener: () => void): void;
}

export interface CaptureDeps {
  readonly window: CaptureWindow;
  /** The page's `fetch`: with `credentials: "include"` it sends ESPN's cookies, as
   * ESPN's own app does. */
  readonly fetch: (
    url: string,
    init: RequestInit,
  ) => Promise<{
    ok: boolean;
    status: number;
    headers?: { get(name: string): string | null };
    json(): Promise<unknown>;
  }>;
  /** Whether the page is hidden now (default: never). */
  readonly hidden?: () => boolean;
  readonly connect: () => CapturePortLike;
  readonly setTimeout: (callback: () => void, ms: number) => unknown;
  readonly clearTimeout: (handle: unknown) => void;
  /** Told of every change of feed or problem (the overlay looks at `feedId`). */
  readonly onChange?: () => void;
  readonly today?: Date;
  /** SHA-256 for owner keys (default: the browser's `crypto.subtle`). */
  readonly digest?: Digest;
  /** Milliseconds now (default `Date.now`), for the past seasons' time budget. */
  readonly now?: () => number;
}

export const READ_TIMEOUT_MS = 15_000;
export const READ_TRIES = 3;
/** Past seasons are a bonus, and every feed start (a reload mid-draft too) waits for
 * them: one try per read, and all of them together within this budget. A read that
 * would run past it is cut to what is left. */
export const HISTORY_BUDGET_MS = 6_000;
/** The waits before ESPN's player list or ranking is asked for again, when it could
 * not be read for the start: these, then every `REREAD_EVERY_MS`, `MAX_REREADS` in all. */
export const REREAD_FIRST_MS = [10_000, 20_000, 40_000] as const;
export const REREAD_EVERY_MS = 60_000;
export const MAX_REREADS = 20;
/** The feed is not started again this soon after our own turn starts. */
export const TURN_HOLD_MS = 5_000;
/** The waits between the first tries at the league: ESPN stumbles when drafts begin,
 * and without the league there is no panel. After these, the reread times. */
export const LEAGUE_RETRY_MS = [1_000, 3_000] as const;
/** The least time between two reads of the league after those first tries. */
export const LEAGUE_GAP_MS = 10_000;
/** The longest `Retry-After` kept to. */
const MAX_RETRY_AFTER_MS = 5 * 60_000;
export const SIGN_IN_PROBLEM =
  "Could not read this league from ESPN. Are you signed in to ESPN in this browser?";
export const NOT_ANSWERING = "ESPN isn't answering. Trying again…";
export const UNKNOWN_LEAGUE = "ESPN doesn't know this league. Reload the page to try again.";

/** ESPN answered, but not with what was asked for. */
class EspnAnswer extends Error {
  constructor(
    readonly status: number,
    readonly retryAfterMs: number,
  ) {
    super(`ESPN answered ${status}`);
  }
}

function retryAfterMs(value: string | null | undefined): number {
  if (value === null || value === undefined || !/^\d{1,4}$/.test(value)) return 0;
  return Math.min(MAX_RETRY_AFTER_MS, Number(value) * 1000);
}
type Json = Record<string, unknown>;
type Start = Extract<CaptureToWorker, { kind: "espnStart" }>;
/** A start and what it was made from, to go back to if a fuller one is refused. */
interface Sent {
  readonly start: Start;
  readonly reads: PlayerReads;
}
/** ESPN's player list and ranking as last read; null is one still not read. */
interface PlayerReads {
  players: unknown[] | null;
  rankings: Map<number, Json> | null;
}
const MAX_PORT_FAILURES = 10;
const FLUSH_MS = 250;
/** A closed draft socket with no new one open for this long: the room isn't heard. */
export const SOCKET_GRACE_MS = 5_000;
const NO_PLAYERS: readonly unknown[] = [];

export class EspnCapture {
  readonly room: DraftRoom | null;
  feedId: string | null = null;
  slot: number | null = null;
  problem: { detail: string; fatal: boolean } | null = null;
  private start: Start | null = null;
  private readonly lines: string[] = [];
  /** Lines of `lines` the worker has been given (on this port). */
  private given = 0;
  private port: CapturePortLike | null = null;
  private portFailures = 0;
  private flushTimer: unknown = null;
  private reconnectTimer: unknown = null;
  private rereadTimer: unknown = null;
  private reads: PlayerReads | null = null;
  /** The last start that got a feed, and the one to go back to. */
  private accepted: Sent | null = null;
  private earlier: Sent | null = null;
  private refused = false;
  private rereadsOver = false;
  /** When our team last went on the clock, while no other team has since. */
  private ownTurnAt: number | null = null;
  private socketTimer: unknown = null;
  /** The room's socket is gone and the worker was told (until a line or a new socket). */
  private socketLost = false;
  private backlogSeen = false;
  private dead = false;
  /** The draft is over: a worker that stopped is left alone until a pick or a bid. */
  private finished = false;
  /** Waiting for the person to come back to the page (ESPN refused the read). */
  private wake: (() => void) | null = null;

  constructor(private readonly deps: CaptureDeps) {
    this.room = draftRoomFromUrl(deps.window.location.href, deps.today);
  }

  /** Start listening and reading. Does nothing on a page that is not a draft room. */
  begin(): void {
    if (this.room === null) return;
    const win = this.deps.window;
    win.addEventListener("message", (event) => this.heard(event));
    const lookedAt = (): void => {
      if (!(this.deps.hidden?.() ?? false)) this.wake?.();
    };
    win.addEventListener("online", lookedAt);
    win.addEventListener("visibilitychange", lookedAt);
    // The tap started first and kept what it heard; ask for it.
    win.postMessage({ kind: TAP_BACKLOG }, win.location.origin);
    this.openPort();
    void this.readLeague(this.room);
  }

  stop(): void {
    this.dead = true;
    if (this.flushTimer !== null) this.deps.clearTimeout(this.flushTimer);
    if (this.reconnectTimer !== null) this.deps.clearTimeout(this.reconnectTimer);
    if (this.rereadTimer !== null) this.deps.clearTimeout(this.rereadTimer);
    this.flushTimer = this.reconnectTimer = this.rereadTimer = null;
    this.socketBack();
    const port = this.port;
    this.port = null;
    try {
      port?.disconnect();
    } catch {
      // Already gone.
    }
  }

  get heardLines(): number {
    return this.lines.length;
  }

  /** ESPN's player list as read so far, for the panel's faces. */
  get playerList(): readonly unknown[] {
    return this.reads?.players ?? NO_PLAYERS;
  }

  /** What the panel should say while the feed runs without ESPN's list or ranking. */
  get notice(): string | null {
    const reads = this.reads;
    if (reads === null) return null;
    const what = reads.players === null ? "player list" : "ranking";
    if (reads.players !== null && reads.rankings !== null) return null;
    if (this.refused) return `ESPN's ${what} could not be used. Suggestions may be off.`;
    if (this.rereadsOver) {
      return `ESPN's ${what} could not be read. Reload this page to try again.`;
    }
    return reads.players === null
      ? "Still reading ESPN's player list. Suggestions may be off."
      : "Still reading ESPN's ranking. The odds are less accurate until then.";
  }

  // ------------------------------------------------------------------ the tap

  private heard(event: MessageEvent): void {
    if (this.dead) return;
    const win = this.deps.window;
    if ((event.source as unknown) !== (win as unknown) || event.origin !== win.location.origin) {
      return;
    }
    const data: unknown = event.data;
    if (typeof data !== "object" || data === null) return;
    const said = data as { kind?: unknown; lines?: unknown; backlog?: unknown; open?: unknown };
    const { kind, lines, backlog } = said;
    if (kind === TAP_SOCKET) {
      this.socketSays(said.open);
      return;
    }
    if (kind !== TAP_LINES || !Array.isArray(lines)) return;
    if (backlog === true) {
      if (this.backlogSeen) return;
      this.backlogSeen = true;
      // Everything the tap heard so far, including what we may have heard live: the
      // server ignores a pick it already has, so the backlog simply replaces ours.
      this.lines.length = 0;
      this.given = 0;
    } else if (!this.backlogSeen) {
      return; // it is in the backlog that is on its way
    }
    this.keep(lines);
  }

  private socketSays(open: unknown): void {
    if (open === true) this.socketBack();
    if (open !== false || this.socketLost || this.socketTimer !== null) return;
    this.socketTimer = this.deps.setTimeout(() => {
      this.socketTimer = null;
      // ESPN closes the socket when a draft ends.
      if (this.finished) return;
      this.flush();
      this.socketLost = true;
      this.say({ kind: "espnQuiet" });
    }, SOCKET_GRACE_MS);
  }

  private socketBack(): void {
    if (this.socketTimer !== null) this.deps.clearTimeout(this.socketTimer);
    this.socketTimer = null;
    this.socketLost = false;
  }

  /** Buffer the lines and pass them on: at once for a pick or a bid, else in a batch. */
  private keep(lines: readonly unknown[]): void {
    // Any script on the page can post this message, not only our tap: filter again,
    // so a line that must not leave the page never does, whoever sent it.
    let urgent = false;
    for (const line of lines)
      for (const kept of forwardable(line)) {
        this.socketLost = false;
        this.lines.push(kept);
        this.watchTurn(kept);
        urgent ||= isUrgent(kept);
      }
    if (this.lines.length > MAX_LINES) {
      const drop = this.lines.length - MAX_LINES;
      this.lines.splice(0, drop);
      this.given = Math.max(0, this.given - drop);
    }
    if (urgent) {
      this.finished = false;
      // A stopped worker knows nothing: opening says the league and every line again.
      if (this.port === null && this.reconnectTimer === null && this.start !== null) {
        this.openPort();
      }
      this.flushNow();
    } else this.scheduleFlush();
  }

  private watchTurn(line: string): void {
    const team = /^SELECTING\s+(\d+)/i.exec(line)?.[1];
    if (team === undefined) return;
    this.ownTurnAt = Number(team) === this.room?.teamId ? this.now() : null;
  }

  private now(): number {
    return (this.deps.now ?? Date.now)();
  }

  // ---------------------------------------------------------------- the league

  private async readJson(
    url: string,
    headers: Record<string, string> = {},
    tries = READ_TRIES,
    timeoutMs = READ_TIMEOUT_MS,
  ): Promise<unknown> {
    let last: unknown = null;
    for (let attempt = 1; attempt <= tries; attempt += 1) {
      const controller = new AbortController();
      const timer = this.deps.setTimeout(() => controller.abort(), timeoutMs);
      try {
        const reply = await this.deps.fetch(url, {
          credentials: "include",
          headers,
          signal: controller.signal,
        });
        if (reply.ok) return await reply.json();
        last = new EspnAnswer(reply.status, retryAfterMs(reply.headers?.get("Retry-After")));
        if (reply.status === 401 || reply.status === 403 || reply.status === 404) break;
      } catch (error) {
        last = error;
      } finally {
        this.deps.clearTimeout(timer);
      }
      if (this.dead) break;
    }
    throw last instanceof Error ? last : new Error("ESPN could not be read");
  }

  /**
   * The league, however long it takes: without it there is no panel. A few quick
   * tries, then slow ones while ESPN doesn't answer. If ESPN refuses (signed out),
   * the next try is when the page is looked at again or the network comes back. The
   * room's lines are kept meanwhile. Undefined: given up (no such league, or stopped).
   */
  private async leagueWhenItCan(room: DraftRoom): Promise<unknown> {
    let misses = 0;
    while (!this.dead) {
      const askedAt = this.now();
      try {
        return await this.readJson(leagueUrl(room), {}, 1);
      } catch (error) {
        if (this.dead) break;
        const status = error instanceof EspnAnswer ? error.status : null;
        if (status === 404) {
          this.setProblem(UNKNOWN_LEAGUE, true);
          break;
        }
        if (status === 401 || status === 403) {
          this.setProblem(SIGN_IN_PROBLEM, true);
          await new Promise<void>((resolve) => (this.wake = resolve));
          this.wake = null;
          const left = askedAt + LEAGUE_GAP_MS - this.now();
          if (left > 0) await this.wait(left);
          continue;
        }
        let wait: number | undefined = LEAGUE_RETRY_MS[misses];
        if (wait === undefined) {
          this.setProblem(NOT_ANSWERING, false);
          wait = REREAD_FIRST_MS[misses - LEAGUE_RETRY_MS.length] ?? REREAD_EVERY_MS;
        }
        misses += 1;
        await this.wait(Math.max(wait, error instanceof EspnAnswer ? error.retryAfterMs : 0));
      }
    }
    return undefined;
  }

  private async readLeague(room: DraftRoom): Promise<void> {
    const league = await this.leagueWhenItCan(room);
    if (league === undefined || this.dead) return;
    if (this.problem !== null) {
      this.problem = null;
      this.deps.onChange?.();
    }
    const reads: PlayerReads = { players: null, rankings: null };
    await this.readMissing(room, reads, READ_TRIES);
    const digest = this.deps.digest ?? webDigest;
    const keys = await ownerKeys(league, room.leagueId, digest).catch(() => new Map());
    const history = await this.readHistory(room, league, digest);
    if (this.dead) return;
    const base = { room, league: leagueForServer(league, keys), history };
    this.startWith(base, reads);
    await this.reread(base, reads);
  }

  /** Read what `reads` still lacks, one request at a time. An answer with nothing in
   * it counts as not read. True when something new was read. */
  private async readMissing(room: DraftRoom, reads: PlayerReads, tries: number): Promise<boolean> {
    let got = false;
    if (reads.players === null) {
      const answer = await this.readJson(
        playersUrl(room),
        { "X-Fantasy-Filter": JSON.stringify({ filterActive: { value: true } }) },
        tries,
      ).catch(() => null);
      if (Array.isArray(answer) && playersForServer(answer).length > 0) {
        reads.players = answer as unknown[];
        got = true;
      }
    }
    if (reads.rankings === null && !this.dead) {
      const answer = await this.readJson(
        rankingsUrl(room),
        { "X-Fantasy-Filter": rankingsFilter(room.season) },
        tries,
      ).catch(() => null);
      const rankings = rankingsFrom(answer, room.season);
      if (rankings.size > 0) {
        reads.rankings = rankings;
        got = true;
      }
    }
    return got;
  }

  /** Give the worker a start with what has been read: the server matches players by
   * Sleeper's record of ESPN ids without the list, and predictions fall back on the
   * models' own order without the ranking. */
  private startWith(
    base: { room: DraftRoom; league: Json; history: Json[] },
    reads: PlayerReads,
  ): void {
    this.earlier = this.accepted ?? this.sent();
    this.start = {
      kind: "espnStart",
      ...base,
      players: playersForServer(reads.players ?? [], reads.rankings ?? new Map()),
    };
    this.reads = { ...reads };
    this.say(this.start);
  }

  private sent(): Sent | null {
    return this.start === null || this.reads === null
      ? null
      : { start: this.start, reads: this.reads };
  }

  /** ESPN is busiest as drafts begin: keep asking for what the start lacks, and start
   * the feed again (as a page reload would) each time something arrives, so at most
   * twice. The worker keeps the draft's lines and sends them to the new feed. */
  private async reread(
    base: { room: DraftRoom; league: Json; history: Json[] },
    reads: PlayerReads,
  ): Promise<void> {
    for (let attempt = 0; attempt < MAX_REREADS; attempt += 1) {
      if (reads.players !== null && reads.rankings !== null) return;
      await this.wait(REREAD_FIRST_MS[attempt] ?? REREAD_EVERY_MS);
      if (this.dead || this.refused) return;
      if (!(await this.readMissing(base.room, reads, 1))) continue;
      while (this.ownTurnAt !== null && this.now() - this.ownTurnAt < TURN_HOLD_MS) {
        await this.wait(this.ownTurnAt + TURN_HOLD_MS - this.now());
      }
      if (this.dead) return;
      this.startWith(base, reads);
      this.deps.onChange?.();
    }
    if (reads.players !== null && reads.rankings !== null) return;
    this.rereadsOver = true;
    this.deps.onChange?.();
  }

  /** One wait at a time; `stop` ends it for good. */
  private wait(ms: number): Promise<void> {
    return new Promise((resolve) => {
      this.rereadTimer = this.deps.setTimeout(() => {
        this.rereadTimer = null;
        resolve();
      }, ms);
    });
  }

  /**
   * The league's earlier seasons, read with the page's login like this one, so each
   * manager can start from their own past drafts. Whatever can't be read is left out:
   * history is a bonus and never stops the feed.
   */
  private async readHistory(room: DraftRoom, league: unknown, digest: Digest): Promise<Json[]> {
    const now = this.deps.now ?? Date.now;
    const deadline = now() + HISTORY_BUDGET_MS;
    const read = (url: string, headers: Record<string, string> = {}): Promise<unknown> => {
      const left = deadline - now();
      if (left <= 0) return Promise.reject(new Error("out of time"));
      return this.readJson(url, headers, 1, left);
    };
    // The seasons are read side by side, so the feed waits for the slowest season's
    // two reads, not for every read in turn.
    const one = async (season: string): Promise<Json | null> => {
      try {
        const past = await read(pastLeagueUrl(room, season));
        const ids = draftedIds(past);
        if (ids.length === 0 || this.dead) return null;
        const players = await read(pastPlayersUrl(season), {
          "X-Fantasy-Filter": pastPlayersFilter(ids),
        }).catch(() => []);
        const keys = await ownerKeys(past, room.leagueId, digest);
        return pastSeasonForServer(season, past, players, keys);
      } catch {
        return null; // That season is left out; the others may still be read.
      }
    };
    const seasons = await Promise.all(pastSeasons(league, room.season).map(one));
    return seasons.filter((season): season is Json => season !== null);
  }

  // ------------------------------------------------------------------ worker

  private openPort(): void {
    if (this.dead) return;
    let port: CapturePortLike;
    try {
      port = this.deps.connect();
    } catch {
      this.setProblem("Handcuff was updated: reload this page.", true);
      this.dead = true; // nothing read from here can reach the worker any more
      return;
    }
    this.port = port;
    this.given = 0;
    port.onMessage((raw) => {
      if (this.port === port) this.fromWorker(raw);
    });
    port.onDisconnect(() => {
      if (this.port === port) this.portLost();
    });
    // A worker that restarted knows nothing: the league and every line again.
    if (this.start !== null) this.say(this.start);
    this.scheduleFlush();
    if (this.socketLost) {
      this.flush();
      this.say({ kind: "espnQuiet" });
    }
  }

  private portLost(): void {
    this.port = null;
    if (this.dead || this.finished || this.reconnectTimer !== null) return;
    this.portFailures += 1;
    // Before the league is read the worker has nothing to answer, and may be stopped
    // for being idle any number of times: keep connecting then.
    if (this.portFailures > MAX_PORT_FAILURES && this.start !== null) {
      this.setProblem("Lost touch with the extension: reload this page.", true);
      return;
    }
    const wait = Math.min(30_000, 1000 * 2 ** (this.portFailures - 1));
    this.reconnectTimer = this.deps.setTimeout(() => {
      this.reconnectTimer = null;
      this.openPort();
    }, wait);
  }

  /** The server says another page of this account leads the draft now, in `feedId`:
   * the overlay follows it (the worker says the same on its next batch). */
  adopt(feedId: string, slot: number | null): void {
    this.feedId = feedId;
    if (slot !== null && Number.isInteger(slot)) this.slot = slot;
    this.deps.onChange?.();
  }

  private fromWorker(raw: unknown): void {
    if (typeof raw !== "object" || raw === null) return;
    const message = raw as WorkerToCapture;
    this.portFailures = 0;
    if (message.kind === "espnFeed" && typeof message.feedId === "string") {
      this.feedId = message.feedId;
      this.slot = Number.isInteger(message.slot) ? message.slot : null;
      this.accepted = this.sent();
      this.finished = false;
      this.problem = null;
      this.deps.onChange?.();
    } else if (message.kind === "espnFinished") {
      this.finished = true;
    } else if (message.kind === "espnRefused" && this.earlier !== null) {
      // The worker went back to that start; say it again if the worker restarts.
      this.start = this.earlier.start;
      this.reads = this.earlier.reads;
      this.refused = true;
      this.deps.onChange?.();
    } else if (message.kind === "espnProblem" && typeof message.detail === "string") {
      this.setProblem(message.detail.slice(0, 200), message.fatal);
    }
  }

  private say(message: CaptureToWorker): void {
    try {
      this.port?.postMessage(message);
    } catch {
      this.portLost();
    }
  }

  private scheduleFlush(): void {
    if (this.flushTimer !== null || this.dead) return;
    this.flushTimer = this.deps.setTimeout(() => {
      this.flushTimer = null;
      this.flush();
    }, FLUSH_MS);
  }

  /** A pick or a bid goes without waiting for a batch. No timer at all: a browser holds
   * a hidden tab's timers back to one a second. */
  private flushNow(): void {
    if (this.flushTimer !== null) this.deps.clearTimeout(this.flushTimer);
    this.flushTimer = null;
    this.flush();
  }

  private flush(): void {
    if (this.port === null) return;
    while (this.given < this.lines.length) {
      const batch = this.lines.slice(this.given, this.given + BATCH);
      this.say({ kind: "espnLines", lines: batch });
      if (this.port === null) return;
      this.given += batch.length;
    }
  }

  private setProblem(detail: string, fatal: boolean): void {
    this.problem = { detail, fatal };
    this.deps.onChange?.();
  }
}
