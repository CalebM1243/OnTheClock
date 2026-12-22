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
  RANKINGS_FILTER,
  webDigest,
  type Digest,
  type DraftRoom,
} from "../core/espn";
import { BATCH, MAX_LINES, type CaptureToWorker, type WorkerToCapture } from "./espn-relay";
import { TAP_BACKLOG, TAP_LINES } from "./espn-tap";

export interface CaptureWindow {
  readonly location: { readonly href: string; readonly origin: string };
  addEventListener(type: "message", listener: (event: MessageEvent) => void): void;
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
  ) => Promise<{ ok: boolean; status: number; json(): Promise<unknown> }>;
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
type Json = Record<string, unknown>;
const MAX_PORT_FAILURES = 10;
const FLUSH_MS = 250;

export class EspnCapture {
  readonly room: DraftRoom | null;
  feedId: string | null = null;
  slot: number | null = null;
  problem: { detail: string; fatal: boolean } | null = null;
  private start: Extract<CaptureToWorker, { kind: "espnStart" }> | null = null;
  private readonly lines: string[] = [];
  /** Lines of `lines` the worker has been given (on this port). */
  private given = 0;
  private port: CapturePortLike | null = null;
  private portFailures = 0;
  private flushTimer: unknown = null;
  private reconnectTimer: unknown = null;
  private backlogSeen = false;
  private dead = false;

  constructor(private readonly deps: CaptureDeps) {
    this.room = draftRoomFromUrl(deps.window.location.href, deps.today);
  }

  /** Start listening and reading. Does nothing on a page that is not a draft room. */
  begin(): void {
    if (this.room === null) return;
    const win = this.deps.window;
    win.addEventListener("message", (event) => this.heard(event));
    // The tap started first and kept what it heard; ask for it.
    win.postMessage({ kind: TAP_BACKLOG }, win.location.origin);
    this.openPort();
    void this.readLeague(this.room);
  }

  stop(): void {
    this.dead = true;
    if (this.flushTimer !== null) this.deps.clearTimeout(this.flushTimer);
    if (this.reconnectTimer !== null) this.deps.clearTimeout(this.reconnectTimer);
    this.flushTimer = this.reconnectTimer = null;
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

  // ------------------------------------------------------------------ the tap

  private heard(event: MessageEvent): void {
    if (this.dead) return;
    const win = this.deps.window;
    if ((event.source as unknown) !== (win as unknown) || event.origin !== win.location.origin) {
      return;
    }
    const data: unknown = event.data;
    if (typeof data !== "object" || data === null) return;
    const { kind, lines, backlog } = data as { kind?: unknown; lines?: unknown; backlog?: unknown };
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

  /** Buffer the lines and pass them on: at once for a pick or a bid, else in a batch. */
  private keep(lines: readonly unknown[]): void {
    // Any script on the page can post this message, not only our tap: filter again,
    // so a line that must not leave the page never does, whoever sent it.
    let urgent = false;
    for (const line of lines)
      for (const kept of forwardable(line)) {
        this.lines.push(kept);
        urgent ||= isUrgent(kept);
      }
    if (this.lines.length > MAX_LINES) {
      const drop = this.lines.length - MAX_LINES;
      this.lines.splice(0, drop);
      this.given = Math.max(0, this.given - drop);
    }
    if (urgent) this.flushNow();
    else this.scheduleFlush();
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
        last = new Error(`ESPN answered ${reply.status}`);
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

  private async readLeague(room: DraftRoom): Promise<void> {
    let league: unknown;
    try {
      league = await this.readJson(leagueUrl(room));
    } catch {
      this.setProblem(
        "Could not read this league from ESPN. Are you signed in to ESPN in this browser?",
        true,
      );
      return;
    }
    let players: unknown;
    try {
      players = await this.readJson(playersUrl(room), {
        "X-Fantasy-Filter": JSON.stringify({ filterActive: { value: true } }),
      });
    } catch {
      // The server matches players by Sleeper's record of ESPN ids without it.
      players = [];
    }
    let rankings: unknown;
    try {
      rankings = await this.readJson(rankingsUrl(room), { "X-Fantasy-Filter": RANKINGS_FILTER });
    } catch {
      // Predictions fall back on the models' own order without ESPN's ranking.
      rankings = null;
    }
    const digest = this.deps.digest ?? webDigest;
    const keys = await ownerKeys(league, room.leagueId, digest).catch(() => new Map());
    const history = await this.readHistory(room, league, digest);
    if (this.dead) return;
    this.start = {
      kind: "espnStart",
      room,
      league: leagueForServer(league, keys),
      players: playersForServer(players, rankingsFrom(rankings)),
      history,
    };
    this.say(this.start);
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
      this.setProblem("OnTheClock was updated: reload this page.", true);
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
  }

  private portLost(): void {
    this.port = null;
    if (this.dead || this.reconnectTimer !== null) return;
    this.portFailures += 1;
    if (this.portFailures > MAX_PORT_FAILURES) {
      this.setProblem("Lost touch with the extension: reload this page.", true);
      return;
    }
    const wait = Math.min(30_000, 1000 * 2 ** (this.portFailures - 1));
    this.reconnectTimer = this.deps.setTimeout(() => {
      this.reconnectTimer = null;
      this.openPort();
    }, wait);
  }

  private fromWorker(raw: unknown): void {
    if (typeof raw !== "object" || raw === null) return;
    const message = raw as WorkerToCapture;
    this.portFailures = 0;
    if (message.kind === "espnFeed" && typeof message.feedId === "string") {
      this.feedId = message.feedId;
      this.slot = Number.isInteger(message.slot) ? message.slot : null;
      this.problem = null;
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
