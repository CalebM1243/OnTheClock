/**
 * The Yahoo draft page's content script logic: read the league with the person's own
 * Yahoo login, hear the draft room's frames from the page script (`yahoo-tap.ts`), and
 * hand both to the background worker, which talks to our server. The worker is ESPN's
 * relay with Yahoo's paths (`YAHOO_PLATFORM`), not a copy.
 *
 * **Requests to Yahoo.** Yahoo answers HTTP 999 when it is asked too often, and another
 * project had a whole site blocked for a while by asking every few seconds. So each
 * address is read once when the room opens, once more when the room's order is first
 * set, and never on a timer. After a 999 nothing is asked for at least two minutes, and
 * the person is told once (in the panel's notice) that Yahoo asked us to slow down.
 *
 * It writes nothing to the page and sends nothing on any socket. While `YAHOO_ROOM` is
 * empty (no recording yet) there is no room, and `begin()` does nothing.
 */
import {
  draftRoomFromUrl,
  forwardable,
  leagueForServer,
  playersForServer,
  readUrl,
  YAHOO_ROOM,
  type YahooRoom,
  type YahooRoomConfig,
} from "../core/yahoo";
import { BATCH, MAX_LINES, type CaptureToWorker, type WorkerToCapture } from "./espn-relay";
import type { CapturePortLike, CaptureWindow } from "./espn-capture";
import { YAHOO_PORT_NAME } from "./yahoo-platform";
import { YAHOO_TAP_BACKLOG, YAHOO_TAP_LINES } from "./yahoo-tap";

/** Nothing is asked of Yahoo for this long after it answers 999. */
export { YAHOO_PORT_NAME };
export const BLOCKED_MS = 2 * 60_000;
export const READ_TIMEOUT_MS = 15_000;
const FLUSH_MS = 250;
const MAX_PORT_FAILURES = 10;
export const BETA_NOTE = "Yahoo is new here. Keep an eye on the board.";

type Start = Extract<CaptureToWorker, { kind: "espnStart" }>;

export interface YahooCaptureDeps {
  readonly window: CaptureWindow;
  /** The page's `fetch`: with `credentials: "include"` it sends Yahoo's cookies. */
  readonly fetch: (
    url: string,
    init: RequestInit,
  ) => Promise<{ ok: boolean; status: number; json(): Promise<unknown> }>;
  readonly connect: () => CapturePortLike;
  readonly setTimeout: (callback: () => void, ms: number) => unknown;
  readonly clearTimeout: (handle: unknown) => void;
  readonly onChange?: () => void;
  readonly today?: Date;
  readonly now?: () => number;
  readonly config?: YahooRoomConfig;
}

export class YahooCapture {
  readonly room: YahooRoom | null;
  feedId: string | null = null;
  slot: number | null = null;
  problem: { detail: string; fatal: boolean } | null = null;
  /** The notice the panel shows: the beta note, or why Yahoo is not being asked. */
  notice: string | null = BETA_NOTE;
  /** How many requests were made to Yahoo (for tests and the log). */
  requests = 0;
  private readonly lines: string[] = [];
  private given = 0;
  private port: CapturePortLike | null = null;
  private portFailures = 0;
  private flushTimer: unknown = null;
  private reconnectTimer: unknown = null;
  private blockedUntil = 0;
  private told999 = false;
  private league: Record<string, unknown> | null = null;
  private players: Record<string, unknown>[] | null = null;
  private orderRead = false;
  private reading = false;
  private retryTimer: unknown = null;
  private retried = false;
  private dead = false;
  private readonly config: YahooRoomConfig;

  constructor(private readonly deps: YahooCaptureDeps) {
    this.config = deps.config ?? YAHOO_ROOM;
    this.room = draftRoomFromUrl(deps.window.location.href, deps.today, this.config);
  }

  begin(): void {
    if (this.room === null) return;
    const win = this.deps.window;
    win.addEventListener("message", (event) => this.heard(event));
    win.postMessage({ kind: YAHOO_TAP_BACKLOG }, win.location.origin);
    this.openPort();
    void this.readAll(this.room);
  }

  stop(): void {
    this.dead = true;
    if (this.flushTimer !== null) this.deps.clearTimeout(this.flushTimer);
    if (this.reconnectTimer !== null) this.deps.clearTimeout(this.reconnectTimer);
    if (this.retryTimer !== null) this.deps.clearTimeout(this.retryTimer);
    this.port?.disconnect();
    this.port = null;
  }

  /** The panel followed another feed (or our own slot changed): take it. */
  adopt(feedId: string, slot: number | null): void {
    this.feedId = feedId;
    if (slot !== null) this.slot = slot;
    this.deps.onChange?.();
  }

  private now(): number {
    return (this.deps.now ?? Date.now)();
  }

  private change(): void {
    this.deps.onChange?.();
  }

  // ------------------------------------------------------------------ the tap

  private heard(event: MessageEvent): void {
    const win = this.deps.window as unknown;
    const data: unknown = event.data;
    if (event.source !== win || typeof data !== "object" || data === null) return;
    const message = data as { kind?: unknown; lines?: unknown };
    if (message.kind !== YAHOO_TAP_LINES || !Array.isArray(message.lines)) return;
    // The tap already cut these; they are cut again here, so a page can't post others.
    const lines = message.lines.flatMap((line) =>
      typeof line === "string" ? forwardable(line) : [],
    );
    if (lines.length === 0) return;
    this.add(lines);
    if (!this.orderRead && lines.some((line) => line.startsWith("R|"))) {
      this.orderRead = true;
      // The order is set: the league is read once more, for the draft positions (or, when
      // the first read is still running or was blocked, that one stands in for it).
      if (this.room !== null) void this.readAll(this.room);
    }
  }

  private add(lines: string[]): void {
    for (const line of lines) this.lines.push(line);
    if (this.lines.length > MAX_LINES) {
      const drop = this.lines.length - MAX_LINES;
      this.lines.splice(0, drop);
      this.given = Math.max(0, this.given - drop);
    }
    this.scheduleFlush();
  }

  // ------------------------------------------------------------- reading Yahoo

  /** Read the league and the players once each, with no retry: a failed read is tried
   * again only when the order is set. Nothing is read while blocked. */
  private async readAll(room: YahooRoom): Promise<void> {
    if (this.dead || this.reading) return;
    if (this.now() < this.blockedUntil) {
      this.retryWhenUnblocked(room);
      return;
    }
    this.reading = true;
    try {
      await this.readOnce(room);
    } finally {
      this.reading = false;
    }
  }

  /** After a block ends with no feed started, try once more (one retry only, never a
   * timer loop), so one failed first read cannot leave the draft unfollowed. */
  private retryWhenUnblocked(room: YahooRoom): void {
    if (this.retried || this.retryTimer !== null || this.feedId !== null) return;
    this.retried = true;
    const wait = Math.max(0, this.blockedUntil - this.now()) + 1_000;
    this.retryTimer = this.deps.setTimeout(() => {
      this.retryTimer = null;
      if (this.feedId === null) void this.readAll(room);
    }, wait);
  }

  private async readOnce(room: YahooRoom): Promise<void> {
    const league = readUrl("league", room, this.config);
    const players = readUrl("players", room, this.config);
    if (league === null || players === null) return;
    const rawLeague = await this.read(league);
    if (this.dead) return;
    if (this.now() < this.blockedUntil) {
      this.retryWhenUnblocked(room);
      return;
    }
    // The players are asked for once; the order being set does not ask for them again.
    const rawPlayers = this.players === null ? await this.read(players) : this.players;
    if (this.dead) return;
    const cutLeague = leagueForServer(rawLeague);
    if (cutLeague !== null) this.league = cutLeague;
    if (this.players === null) this.players = playersForServer(rawPlayers);
    if (this.league === null || this.players === null) {
      if (this.now() < this.blockedUntil) this.retryWhenUnblocked(room);
      if (this.now() >= this.blockedUntil && this.problem === null) {
        this.problem = {
          detail: "Handcuff could not read this league from Yahoo, so it is not following it.",
          fatal: false,
        };
        this.change();
      }
      return;
    }
    this.sendStart(room);
  }

  private async read(url: string): Promise<unknown> {
    this.requests += 1;
    try {
      const reply = await this.deps.fetch(url, { credentials: "include" });
      if (reply.status === 999) {
        this.blockedUntil = this.now() + BLOCKED_MS;
        if (!this.told999) {
          this.told999 = true;
          this.problem = {
            detail:
              this.feedId === null
                ? "Yahoo asked us to slow down, so Handcuff waits two minutes and then tries once more."
                : "Yahoo asked us to slow down, so Handcuff stops asking it for two minutes. " +
                  "Your draft is still followed from the room itself.",
            fatal: false,
          };
          this.change();
        }
        return null;
      }
      if (!reply.ok) return null;
      return await reply.json();
    } catch {
      return null;
    }
  }

  private sendStart(room: YahooRoom): void {
    if (this.league === null || this.players === null) return;
    const start: Start = {
      kind: "espnStart",
      room: { leagueId: room.leagueId, season: room.season, teamId: room.teamId },
      league: this.league,
      players: this.players,
    };
    this.post(start);
  }

  // ------------------------------------------------------------------- the worker

  private post(message: CaptureToWorker): void {
    try {
      this.port?.postMessage(message);
    } catch {
      this.portLost();
    }
  }

  private openPort(): void {
    if (this.dead) return;
    const port = this.deps.connect();
    this.port = port;
    this.given = 0;
    port.onMessage((raw) => this.fromWorker(raw));
    port.onDisconnect(() => this.portLost());
    if (this.league !== null && this.players !== null && this.room !== null) {
      this.sendStart(this.room);
    }
    this.scheduleFlush();
  }

  private portLost(): void {
    this.port = null;
    if (this.dead || this.reconnectTimer !== null) return;
    this.portFailures += 1;
    if (this.portFailures > MAX_PORT_FAILURES) return;
    this.reconnectTimer = this.deps.setTimeout(
      () => {
        this.reconnectTimer = null;
        this.openPort();
      },
      Math.min(30_000, 500 * 2 ** this.portFailures),
    );
  }

  private fromWorker(raw: unknown): void {
    if (typeof raw !== "object" || raw === null) return;
    const message = raw as WorkerToCapture;
    this.portFailures = 0;
    if (message.kind === "espnFeed") {
      this.feedId = message.feedId;
      this.slot = message.slot;
      this.problem = null;
      this.change();
    } else if (message.kind === "espnProblem") {
      this.problem = { detail: message.detail, fatal: message.fatal };
      this.change();
    }
  }

  private scheduleFlush(): void {
    if (this.flushTimer !== null || this.dead) return;
    this.flushTimer = this.deps.setTimeout(() => {
      this.flushTimer = null;
      this.flush();
    }, FLUSH_MS);
  }

  private flush(): void {
    if (this.port === null) return;
    while (this.given < this.lines.length) {
      const batch = this.lines.slice(this.given, this.given + BATCH);
      this.post({ kind: "espnLines", lines: batch });
      this.given += batch.length;
    }
  }
}
