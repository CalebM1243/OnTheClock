/**
 * The background worker's half of ESPN capture, without `chrome`: for each ESPN draft
 * page, start a feed on the server with the league the page read, then pass the draft
 * room's lines on to it, in order, one request at a time.
 *
 * The worker holds the token and each feed's write key; the page never sees either.
 * Nothing here waits without an end or retries without a limit:
 *
 * - every request is given up after `requestSeconds`;
 * - a failed request is tried again after 1, 2, 4 ... up to 60 seconds (or what the
 *   server's `Retry-After` says, within that; the room's next line tries at once,
 *   except after a 429, whose wait is kept), and
 *   only after `maxFailures` failures in a row *and* `giveUpSeconds` (30 minutes) of
 *   them is the page told the server can't be reached: the room's clock ticks every
 *   5 s, so failures alone came 30 in 2.5 minutes, and a home network down that long
 *   ended the capture until the page was reloaded;
 * - a feed the server has ended (404) is started again, with every line so far, at
 *   most `maxRestarts` times;
 * - a feed the server ended because a newer page of the same account started its own
 *   (409, `movedTo`) is not started again: this page follows the newer feed, keeps the
 *   room's lines, and asks the old feed id every `HEARTBEAT_MS` with an empty batch.
 *   Only when that answers 404 (the newer page closed, or went quiet) does it start a
 *   feed of its own, with every line;
 * - a page whose room's socket is gone (`espnQuiet`) has the server told goodbye and
 *   beats no more, until the room sends a line again;
 * - an answer that says the draft is `complete` ends the sending: no heartbeats and
 *   no new feed until the room sends a pick or a bid again (a commissioner's undo);
 * - the lines kept per page are capped at `MAX_LINES`.
 */
import { BAD_ANSWER, errorText } from "../core/words";
import { isHostAnswer, mayBeHostAnswer, SERVER_OFF_DRAFT } from "../core/host-answer";
import { isUrgent, MAX_LINE_CHARS } from "../core/espn";
import type { Timers } from "../core/channel";
import { serverFor, type ServerSettings } from "./settings";
import { isRecord } from "../core/guards";

export const ESPN_PORT_NAME = "ontheclock-espn-capture";
export const FEED_ID = /^espn-[0-9a-f]{32}$/;
export const MAX_LINES = 20_000;
export const BATCH = 500;
/** Quiet this long and the server marks the board stale (its `quiet_seconds` is 40 s;
 * an older extension beat every 30 s). */
export const HEARTBEAT_MS = 10_000;
export const FLUSH_DELAY_MS = 400;
/** The least time between two batches that new lines start: the server takes two a
 * second from a feed (after a burst), so a bidding war must not send faster. */
export const MIN_BATCH_GAP_MS = 500;
const MAX_START_CHARS = 2_000_000;
const REFUSED_TOKEN = "You're not signed in any more. Open the settings and sign in again.";

export interface Room {
  readonly leagueId: string;
  readonly season: string;
  readonly teamId: number | null;
}

export type CaptureToWorker =
  | {
      readonly kind: "espnStart";
      readonly room: Room;
      readonly league: Record<string, unknown>;
      readonly players: readonly Record<string, unknown>[];
      /** The league's earlier seasons (league and drafted players each), newest first. */
      readonly history?: readonly Record<string, unknown>[];
    }
  | { readonly kind: "espnLines"; readonly lines: readonly string[] }
  /** The draft room's socket closed and no new one opened: the room isn't heard. */
  | { readonly kind: "espnQuiet" }
  | { readonly kind: "ping" };

export type WorkerToCapture =
  | { readonly kind: "espnFeed"; readonly feedId: string; readonly slot: number | null }
  /** The server can't take a newer start: the one before it stays in use. */
  | { readonly kind: "espnRefused" }
  /** The draft is over: the page need not reconnect until a pick or a bid. */
  | { readonly kind: "espnFinished" }
  | { readonly kind: "espnProblem"; readonly detail: string; readonly fatal: boolean };

/** Check a message from an ESPN page before acting on it. */
export function readCaptureMessage(value: unknown): CaptureToWorker | null {
  if (typeof value !== "object" || value === null) return null;
  const message = value as Record<string, unknown>;
  switch (message.kind) {
    case "ping":
      return { kind: "ping" };
    case "espnQuiet":
      return { kind: "espnQuiet" };
    case "espnLines":
      return readLines(message);
    case "espnStart":
      return readStart(message);
    default:
      return null;
  }
}

function readLines(message: Record<string, unknown>): CaptureToWorker | null {
  const { lines } = message;
  if (!Array.isArray(lines) || lines.length > BATCH) return null;
  if (!lines.every((l) => typeof l === "string" && l.length <= MAX_LINE_CHARS)) return null;
  return { kind: "espnLines", lines: lines as string[] };
}

/** Most past seasons a start may carry (the server takes five). */
export const MAX_HISTORY = 5;

function readStart(message: Record<string, unknown>): CaptureToWorker | null {
  const { room, league, players, history } = message;
  const read = readRoom(room);
  if (read === null) return null;
  if (!isRecord(league)) return null;
  if (!Array.isArray(players) || players.length > 6000) return null;
  // A start without history (an older page script) is still a start.
  const past = history === undefined ? [] : history;
  if (!Array.isArray(past) || past.length > MAX_HISTORY || !past.every(isRecord)) return null;
  return {
    kind: "espnStart",
    room: read,
    league,
    players: players as Record<string, unknown>[],
    history: past,
  };
}

function readRoom(room: unknown): Room | null {
  if (typeof room !== "object" || room === null) return null;
  const { leagueId, season, teamId } = room as Record<string, unknown>;
  if (typeof leagueId !== "string" || !/^\d{1,12}$/.test(leagueId)) return null;
  if (typeof season !== "string" || !/^\d{4}$/.test(season)) return null;
  if (teamId !== null && !(Number.isInteger(teamId) && (teamId as number) >= 1)) return null;
  return { leagueId, season, teamId: teamId as number | null };
}

export interface CapturePort {
  postMessage(message: WorkerToCapture): void;
  disconnect(): void;
}

export interface Reply {
  readonly status: number;
  readonly headers: { get(name: string): string | null };
  json(): Promise<unknown>;
}

export interface EspnRelayDeps {
  readonly loadSettings: () => Promise<ServerSettings>;
  readonly fetch: (
    url: string,
    init: { method: "POST"; headers: Record<string, string>; body: string; signal: AbortSignal },
  ) => Promise<Reply>;
  readonly timers: Timers;
  /** A page's draft ended (true), or goes on after all. `room` is the draft's. */
  readonly over?: (port: CapturePort, over: boolean, room: Room | null) => void;
  readonly log?: (text: string) => void;
  readonly requestSeconds?: number;
  readonly maxFailures?: number;
  readonly maxRestarts?: number;
  readonly giveUpSeconds?: number;
}

/** The room's league when it is the person's to keep: none for a room of ESPN's mock
 * draft lobby, whose team number is only their seat in it. */
function ownRoom(start: Capture["start"]): Room | null {
  if (start === null) return null;
  const { settings } = start.league as {
    settings?: { draftSettings?: { leagueSubType?: unknown } };
  };
  return settings?.draftSettings?.leagueSubType === "MOCKDRAFT_LOBBY" ? null : start.room;
}

interface Capture {
  start: Extract<CaptureToWorker, { kind: "espnStart" }> | null;
  /** The last start that got a feed. */
  good: Capture["start"];
  /** What to go back to if the server refuses `start`. */
  earlier: Capture["start"];
  feed: { feedId: string; writeKey: string } | null;
  /** Our own ESPN team's draft slot, from the last feed this page started. */
  slot: number | null;
  /** The feed id the page was last told. */
  told: string | null;
  /** While a newer page leads: the feed it started. `feed` is then this page's old one,
   * only asked after, never fed or told goodbye. */
  following: string | null;
  /** A line came since the last ask while following. */
  heard: boolean;
  /** Every line so far (the oldest dropped past `MAX_LINES`). */
  lines: string[];
  /** Lines of `lines` the current feed has been sent. */
  sent: number;
  busy: boolean;
  failures: number;
  /** When this run of failures began (`timers.now()`), or null. */
  troubleSince: number | null;
  restarts: number;
  /** The server said the draft is over: nothing is sent until a pick or a bid. */
  finished: boolean;
  /** The room isn't heard: once everything is sent, goodbye rather than a heartbeat. */
  quiet: boolean;
  timer: unknown;
  /** When `timer` is due (`timers.now()`). */
  due: number;
  /** Nothing is sent before this (`timers.now()`): a 429 asked for the wait. */
  holdUntil: number;
  /** When the last batch of lines was sent, or null. */
  postedAt: number | null;
  /** Counts starts, so an answer for an older start is dropped. */
  generation: number;
  stopped: boolean;
}

/** What a server's answer carries that we use, checked. */
function readStarted(
  body: unknown,
  teamId: number | null,
): { feedId: string; writeKey: string; slot: number | null } | null {
  if (typeof body !== "object" || body === null) return null;
  const { feedId, writeKey, context } = body as Record<string, unknown>;
  if (typeof feedId !== "string" || !FEED_ID.test(feedId)) return null;
  if (typeof writeKey !== "string" || writeKey.length < 16 || writeKey.length > 128) return null;
  let slot: number | null = null;
  if (teamId !== null && typeof context === "object" && context !== null) {
    const managers = (context as { managers?: unknown }).managers;
    if (Array.isArray(managers)) {
      for (const manager of managers) {
        const m = manager as { platformId?: unknown; draftSlot?: unknown };
        if (m.platformId === String(teamId) && Number.isInteger(m.draftSlot)) {
          slot = m.draftSlot as number;
        }
      }
    }
  }
  return { feedId, writeKey, slot };
}

/** What the server answered, its body read (when asked for) within the deadline. */
interface Answer {
  readonly status: number;
  readonly headers: { get(name: string): string | null };
  /** The body as JSON; undefined when not read or not JSON. */
  readonly json: unknown;
  /** The hosting answered, not Handcuff (the server is switched off): see host-answer.ts. */
  readonly host: boolean;
}

function detailOf(answer: Answer): string {
  const body = answer.json as { detail?: unknown } | null | undefined;
  if (typeof body === "object" && body !== null && typeof body.detail === "string")
    return body.detail.slice(0, 200);
  return errorText(answer.status);
}

function saysComplete(answer: Answer | null): boolean {
  const body = answer?.json as { complete?: unknown } | null | undefined;
  return typeof body === "object" && body !== null && body.complete === true;
}

function whyRefused(answer: Answer | null): string | undefined {
  return answer?.status === 429 ? detailOf(answer) : undefined;
}

function retryNote(reply: Answer | null, why: string | undefined): string {
  if (reply === null) return "We can't connect; trying again.";
  if (reply.host) return SERVER_OFF_DRAFT;
  return why === undefined ? "We're busy right now; trying again." : `${why}; trying again.`;
}

export class EspnRelay {
  private readonly pages = new Map<CapturePort, Capture>();
  private readonly requestMs: number;
  private readonly maxFailures: number;
  private readonly maxRestarts: number;
  private readonly giveUpMs: number;

  constructor(private readonly deps: EspnRelayDeps) {
    this.requestMs = (deps.requestSeconds ?? 15) * 1000;
    this.maxFailures = deps.maxFailures ?? 30;
    this.maxRestarts = deps.maxRestarts ?? 5;
    this.giveUpMs = (deps.giveUpSeconds ?? 30 * 60) * 1000;
  }

  get size(): number {
    return this.pages.size;
  }

  connected(port: CapturePort): void {
    if (this.pages.size >= 8) {
      port.disconnect();
      return;
    }
    this.pages.set(port, {
      start: null,
      good: null,
      earlier: null,
      feed: null,
      slot: null,
      told: null,
      following: null,
      heard: false,
      lines: [],
      sent: 0,
      busy: false,
      failures: 0,
      troubleSince: null,
      restarts: 0,
      finished: false,
      quiet: false,
      timer: null,
      due: 0,
      holdUntil: 0,
      postedAt: null,
      generation: 0,
      stopped: false,
    });
  }

  disconnected(port: CapturePort): void {
    const capture = this.pages.get(port);
    this.pages.delete(port);
    if (capture === undefined) return;
    capture.stopped = true;
    this.clearTimer(capture);
    // The draft tab's connection closed (the tab, or the computer, went away): the
    // server hears it now rather than after its quiet time.
    // A page that follows has no feed of its own to say goodbye for.
    if (capture.feed !== null && capture.following === null) void this.sayGoodbye(capture.feed);
  }

  /** Tell the server once, best effort, that the tab is gone. An older server answers
   * 404, a failed request is not tried again: the quiet time still covers both. */
  private async sayGoodbye(feed: { feedId: string; writeKey: string }): Promise<void> {
    try {
      const settings = await this.deps.loadSettings();
      const checked = serverFor(settings);
      if (!checked.ok) return;
      await this.post(
        { url: checked.url, token: settings.token },
        `/api/v1/espn/feeds/${feed.feedId}/goodbye`,
        { writeKey: feed.writeKey },
        false,
      );
    } catch {
      // Nothing to do: the server notices the silence by itself.
    }
  }

  /** The server settings changed: every page starts its feed again on them. */
  settingsChanged(): void {
    for (const [port, capture] of this.pages) {
      if (capture.start === null) continue;
      capture.feed = null;
      capture.following = null;
      capture.failures = 0;
      capture.troubleSince = null;
      capture.restarts = 0;
      void this.begin(port, capture);
    }
  }

  received(port: CapturePort, raw: unknown): void {
    const capture = this.pages.get(port);
    if (capture === undefined) return;
    const message = readCaptureMessage(raw);
    if (message === null) return;
    switch (message.kind) {
      case "ping":
        return;
      case "espnQuiet":
        this.roomLost(port, capture);
        return;
      case "espnStart":
        if (JSON.stringify(message).length > MAX_START_CHARS) {
          if (capture.start !== null) {
            // A fuller start that can't be sent: the feed we have goes on.
            this.tell(port, { kind: "espnRefused" });
            return;
          }
          this.tell(port, {
            kind: "espnProblem",
            detail: "The league is too large to send.",
            fatal: true,
          });
          return;
        }
        capture.earlier = capture.good ?? capture.start;
        capture.start = message;
        // A newer page leads: this page's fuller start waits until it has to take over. A
        // feed of its own now would end the leader's, though this room may have gone quiet.
        if (capture.following !== null) return;
        capture.feed = null;
        capture.following = null;
        capture.failures = 0;
        capture.troubleSince = null;
        capture.restarts = 0;
        void this.begin(port, capture);
        return;
      case "espnLines":
        for (const line of message.lines) capture.lines.push(line);
        if (message.lines.length > 0) {
          capture.heard = true;
          capture.quiet = false;
        }
        if (capture.lines.length > MAX_LINES) {
          const drop = capture.lines.length - MAX_LINES;
          capture.lines.splice(0, drop);
          capture.sent = Math.max(0, capture.sent - drop);
        }
        this.linesArrived(port, capture, message.lines.some(isUrgent));
        return;
    }
  }

  // ------------------------------------------------------------------ requests

  /**
   * One request, given up on after `requestSeconds`: the answer's body too, when
   * `read` asks for it (a body that stops arriving must not leave the feed waiting for
   * ever, and nothing may be awaited after the answer: the page could have moved on).
   * Null when it failed or ran out of time.
   */
  private async post(
    settings: { url: string; token: string },
    path: string,
    body: unknown,
    read: boolean,
  ): Promise<Answer | null> {
    const controller = new AbortController();
    let timer: unknown = null;
    const late = new Promise<null>((resolve) => {
      timer = this.deps.timers.set(() => {
        controller.abort();
        resolve(null);
      }, this.requestMs);
    });
    const call = async (): Promise<Answer | null> => {
      const reply = await this.deps.fetch(`${settings.url}${path}`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(settings.token === "" ? {} : { Authorization: `Bearer ${settings.token}` }),
        },
        body: JSON.stringify(body),
        signal: controller.signal,
      });
      let json: unknown = undefined;
      // The body also tells the host's "Application not found" from our own 404.
      if (read || mayBeHostAnswer(reply.status)) json = await reply.json().catch(() => undefined);
      return {
        status: reply.status,
        headers: reply.headers,
        json,
        // Our own "busy" answers may carry Retry-After; the host's never do.
        host: reply.headers.get("Retry-After") === null && isHostAnswer(reply.status, json),
      };
    };
    try {
      // Network down, or given up on: null.
      return await Promise.race([call().catch(() => null), late]);
    } finally {
      this.deps.timers.clear(timer);
    }
  }

  private async server(port: CapturePort): Promise<{ url: string; token: string } | null> {
    let settings: ServerSettings;
    try {
      settings = await this.deps.loadSettings();
    } catch {
      this.tell(port, {
        kind: "espnProblem",
        detail: "The saved settings could not be read.",
        fatal: true,
      });
      return null;
    }
    const checked = serverFor(settings);
    if (!checked.ok) {
      this.tell(port, { kind: "espnProblem", detail: checked.problem, fatal: true });
      return null;
    }
    return { url: checked.url, token: settings.token };
  }

  private async begin(port: CapturePort, capture: Capture): Promise<void> {
    const start = capture.start;
    if (start === null || capture.stopped) return;
    this.clearTimer(capture);
    this.wake(port, capture);
    capture.generation += 1;
    const generation = capture.generation;
    capture.busy = true;
    const server = await this.server(port);
    if (this.gone(port, capture, generation)) return;
    if (server === null) {
      capture.busy = false;
      return;
    }
    const reply = await this.post(
      server,
      "/api/v1/espn/feeds",
      {
        leagueId: start.room.leagueId,
        season: start.room.season,
        league: start.league,
        players: start.players,
        history: start.history ?? [],
        // The person's own team, so another device can pick it for them.
        teamId: start.room.teamId,
      },
      true,
    );
    if (this.gone(port, capture, generation)) return;
    capture.busy = false;
    if (reply !== null && reply.status === 201) {
      const started = readStarted(reply.json ?? null, start.room.teamId);
      if (started === null) {
        this.tell(port, {
          kind: "espnProblem",
          detail: BAD_ANSWER,
          fatal: true,
        });
        return;
      }
      capture.good = start;
      capture.feed = { feedId: started.feedId, writeKey: started.writeKey };
      capture.following = null;
      capture.slot = started.slot;
      capture.told = started.feedId;
      capture.sent = 0;
      capture.holdUntil = 0;
      capture.failures = 0;
      capture.troubleSince = null;
      this.tell(port, { kind: "espnFeed", feedId: started.feedId, slot: started.slot });
      this.schedule(port, capture, 0);
      return;
    }
    if (reply !== null && [400, 401, 403, 413, 422].includes(reply.status)) {
      this.refused(port, capture, reply);
      return;
    }
    // A 429 names why (for example, the account already follows its limit of drafts):
    // say that instead of a vague "busy", and keep trying as the place frees up.
    this.failed(port, capture, reply, () => void this.begin(port, capture), whyRefused(reply));
  }

  /** The server won't take this start: go back to the one before it, else stop. */
  private refused(port: CapturePort, capture: Capture, reply: Answer): void {
    if (capture.earlier !== null && [400, 413, 422].includes(reply.status)) {
      // Never let a fuller start cost the board: go back to the one that worked.
      capture.start = capture.earlier;
      capture.earlier = null;
      this.tell(port, { kind: "espnRefused" });
      void this.begin(port, capture);
      return;
    }
    const detail = reply.status === 401 ? REFUSED_TOKEN : detailOf(reply);
    this.tell(port, { kind: "espnProblem", detail, fatal: true });
  }

  private async flush(port: CapturePort, capture: Capture): Promise<void> {
    const feed = capture.feed;
    if (feed === null || capture.busy || capture.stopped) return;
    this.clearTimer(capture);
    const generation = capture.generation;
    capture.busy = true;
    const server = await this.server(port);
    if (this.gone(port, capture, generation)) return;
    if (server === null) {
      capture.busy = false;
      return;
    }
    // A following page sends no lines to the feed it asks after: the ask carries only
    // the newest line heard since the last ask (else nothing), which tells the server
    // this page's room is alive. Heartbeats alone never move the lead from a page whose
    // own room died.
    const asking = capture.following !== null;
    const newest = capture.lines.at(-1);
    const batch = asking
      ? capture.heard && newest !== undefined
        ? [newest]
        : []
      : capture.lines.slice(capture.sent, capture.sent + BATCH);
    capture.heard = false;
    capture.postedAt = this.deps.timers.now();
    const reply = await this.post(
      server,
      `/api/v1/espn/feeds/${feed.feedId}/frames`,
      { writeKey: feed.writeKey, lines: batch },
      true,
    );
    if (this.gone(port, capture, generation)) return;
    capture.busy = false;
    this.sentLines(port, capture, reply, asking ? 0 : batch.length);
  }

  /** What follows the server's answer (or none) to a batch of `count` lines. */
  private sentLines(
    port: CapturePort,
    capture: Capture,
    reply: Answer | null,
    count: number,
  ): void {
    const status = reply?.status;
    if (reply?.host === true) {
      // Not "the feed was ended": the hosting answered. Keep the lines and try again.
      this.failed(port, capture, reply, () => void this.flush(port, capture));
      return;
    }
    switch (status) {
      case 200: {
        capture.following = null;
        capture.sent = Math.min(capture.lines.length, capture.sent + count);
        capture.failures = 0;
        capture.troubleSince = null;
        if (saysComplete(reply)) {
          this.finish(port, capture);
          return;
        }
        capture.restarts = 0;
        this.scheduleRest(port, capture);
        return;
      }
      case 409:
        this.follow(port, capture, reply);
        return;
      case 404:
      case 403:
        // The feed was ended (the server restarted, or it was quiet too long, or the
        // newer page that led has closed): start a new one and send it everything again.
        this.restart(port, capture);
        return;
      case 413:
      case 422:
        // A batch the server can't take would block every line after it.
        this.deps.log?.(`ESPN lines refused (${String(status)}); skipped`);
        capture.sent = Math.min(capture.lines.length, capture.sent + count);
        this.scheduleRest(port, capture);
        return;
      case 401:
        this.tell(port, { kind: "espnProblem", detail: REFUSED_TOKEN, fatal: true });
        return;
      default:
        this.failed(port, capture, reply, () => void this.flush(port, capture));
    }
  }

  /** The board is full: stop here, unless a pick the answer had not reached waits. The
   * lines are kept, so a later pick (a commissioner's undo) can start a feed again. */
  private finish(port: CapturePort, capture: Capture): void {
    if (capture.lines.slice(capture.sent).some(isUrgent)) {
      this.scheduleRest(port, capture);
      return;
    }
    capture.finished = true;
    capture.sent = capture.lines.length;
    this.clearTimer(capture);
    this.deps.over?.(port, true, ownRoom(capture.start));
    this.tell(port, { kind: "espnFinished" });
  }

  private wake(port: CapturePort, capture: Capture): void {
    if (!capture.finished) return;
    capture.finished = false;
    this.deps.over?.(port, false, ownRoom(capture.start));
  }

  /** The server ended this page's feed for a newer page's: follow that one. */
  private follow(port: CapturePort, capture: Capture, reply: Answer | null): void {
    const body = reply?.json as { movedTo?: unknown } | null | undefined;
    const movedTo = typeof body === "object" && body !== null ? body.movedTo : undefined;
    if (typeof movedTo !== "string" || !FEED_ID.test(movedTo)) {
      // Not an answer we know how to follow: back off like any other failure.
      this.failed(port, capture, reply, () => void this.flush(port, capture));
      return;
    }
    capture.following = movedTo;
    capture.failures = 0;
    capture.troubleSince = null;
    capture.restarts = 0;
    if (capture.told !== movedTo) {
      capture.told = movedTo;
      this.tell(port, { kind: "espnFeed", feedId: movedTo, slot: capture.slot });
    }
    this.schedule(port, capture, HEARTBEAT_MS);
  }

  /** A new feed for the same page, which is sent every line again; past
   * `maxRestarts` in a row, the page is told to reload instead. */
  private restart(port: CapturePort, capture: Capture): void {
    capture.restarts += 1;
    capture.feed = null;
    if (capture.restarts > this.maxRestarts) {
      this.tell(port, {
        kind: "espnProblem",
        detail: "This draft's feed keeps ending; reload the page to try again.",
        fatal: true,
      });
      return;
    }
    void this.begin(port, capture);
  }

  private failed(
    port: CapturePort,
    capture: Capture,
    reply: Answer | null,
    again: () => void,
    why?: string,
  ): void {
    capture.failures += 1;
    const now = this.deps.timers.now();
    capture.troubleSince ??= now;
    if (capture.failures > this.maxFailures && now - capture.troubleSince >= this.giveUpMs) {
      this.tell(port, {
        kind: "espnProblem",
        detail: "We can't connect; reload the page to try again.",
        fatal: true,
      });
      return;
    }
    let wait = Math.min(60_000, 1000 * 2 ** (capture.failures - 1));
    const after = reply?.headers.get("Retry-After");
    if (after !== null && after !== undefined && /^\d{1,4}$/.test(after))
      wait = Math.min(60_000, Number(after) * 1000);
    this.tell(port, { kind: "espnProblem", detail: retryNote(reply, why), fatal: false });
    if (reply?.status === 429) capture.holdUntil = now + wait;
    this.arm(capture, wait, again);
  }

  /** After an answer: what is still unsent, else the heartbeat. A full batch (a new feed
   * being told the whole draft) goes at once, within the burst the server allows; lines
   * that came during the request keep to the same pace as any new ones. */
  private scheduleRest(port: CapturePort, capture: Capture): void {
    const left = capture.lines.length - capture.sent;
    if (left === 0 && capture.quiet) this.leave(capture);
    else if (left === 0) this.schedule(port, capture, HEARTBEAT_MS);
    else if (left >= BATCH) this.schedule(port, capture, 0);
    else this.linesArrived(port, capture, capture.lines.slice(capture.sent).some(isUrgent));
  }

  /** The room's socket is gone though the tab is open: send what is left, then say
   * goodbye so the server marks the board as behind in seconds. */
  private roomLost(port: CapturePort, capture: Capture): void {
    // A following page has no feed of its own to say goodbye for.
    if (capture.finished || capture.quiet || capture.following !== null) return;
    capture.quiet = true;
    if (capture.busy || capture.feed === null) return;
    this.scheduleRest(port, capture);
  }

  private leave(capture: Capture): void {
    this.clearTimer(capture);
    if (capture.feed !== null) void this.sayGoodbye(capture.feed);
  }

  /** Send newly arrived lines soon: a pick or a bid at once, the rest after a short
   * wait for company. A send already due sooner is left alone: put off by each new
   * line, a room that talked without a pause would never be sent. */
  private linesArrived(port: CapturePort, capture: Capture, urgent: boolean): void {
    // Following: the lines are kept (for a take-over); the heartbeat asks, nothing else.
    if (capture.following !== null) return;
    if (capture.finished && !urgent) return;
    this.wake(port, capture);
    const now = this.deps.timers.now();
    const gap = capture.postedAt === null ? 0 : capture.postedAt + MIN_BATCH_GAP_MS - now;
    const ms = Math.max(urgent ? 0 : FLUSH_DELAY_MS, gap, capture.holdUntil - now);
    if (capture.timer !== null && capture.due <= now + ms) return;
    this.schedule(port, capture, ms);
  }

  private schedule(port: CapturePort, capture: Capture, ms: number): void {
    if (capture.feed === null || capture.busy || capture.stopped) return;
    this.arm(capture, ms, () => void this.flush(port, capture));
  }

  /** The page's one timer (a send or a retry), and when it is due. */
  private arm(capture: Capture, ms: number, run: () => void): void {
    this.clearTimer(capture);
    capture.due = this.deps.timers.now() + ms;
    capture.timer = this.deps.timers.set(() => {
      capture.timer = null;
      run();
    }, ms);
  }

  private clearTimer(capture: Capture): void {
    if (capture.timer !== null) this.deps.timers.clear(capture.timer);
    capture.timer = null;
  }

  private gone(port: CapturePort, capture: Capture, generation: number): boolean {
    return this.pages.get(port) !== capture || capture.generation !== generation || capture.stopped;
  }

  private tell(port: CapturePort, message: WorkerToCapture): void {
    if (!this.pages.has(port)) return;
    try {
      port.postMessage(message);
    } catch {
      this.disconnected(port);
    }
  }
}
