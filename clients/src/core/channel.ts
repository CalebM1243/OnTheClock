/**
 * One live channel to the server: connect, say hello, pass on what arrives, and come
 * back after a drop.
 *
 * Nothing here waits without an end, and nothing retries without a limit:
 *
 * - a socket that does not open within `connectSeconds` is closed and counted as a
 *   failed try;
 * - after a drop the next try waits (a little after a server restart, a minute when
 *   the server says it is full, otherwise 1, 2, 4 ... up to 5 seconds for the first
 *   3 minutes of trouble, then up to 30 seconds; 1, 2, 4 ... 30 throughout when the
 *   server is up but can't read the draft, 4503), with some
 *   randomness so a room of clients does not come back in the same instant;
 * - it stops and says so only after `maxFailures` tries in a row that did not hold
 *   *and* `giveUpSeconds` (30 minutes) of trying: a server restarting, or a home
 *   network that is down for a few minutes, mid-draft, is waited out at the 30-second
 *   pace rather than left for the person to notice and press Retry. A try holds when
 *   the server answered and the connection then lasted `stableSeconds`; a server that
 *   answers and hangs up straight away, again and again, is therefore backed off from
 *   and given up on like one that is down. `retry()` (a button for the person) starts
 *   over, `online()` (the browser saying the network is back) skips the wait, and
 *   `offline()` (the browser saying it is gone) drops a connection at once instead of
 *   waiting for its silence to show;
 * - a connection that goes silent is dropped and made again. A dead network tells a
 *   browser nothing: no close arrives, and the socket looks open for minutes while
 *   the board on the panel goes stale. A server that says `beatSeconds` on its board
 *   sends something at least that often, so hearing nothing for `QUIET_BEATS` beats
 *   (at least `QUIET_MIN_MS`) means the connection is gone. When the page is looked at
 *   again or the network comes back (`online()`), one beat late is enough: a phone that
 *   was locked, or in another app, or changed networks, comes back to a dead connection
 *   that still looks open, and the person looks now;
 * - a close code that trying again cannot fix (wrong token, no such draft, a client
 *   bug) stops it at once.
 *
 * The server never has to be asked for anything: after the hello it only sends, and
 * a reconnecting client is sent the whole board again. What a client may say after
 * the hello is a hint that its draft page has just heard a pick (`pickSeen`), so the
 * server reads the picks sooner, and whether its page is on the screen (`hidden`,
 * `shown`), so a phone message about a near pick goes only when it isn't.
 */
import { DRAFT_ID, ESPN_FEED_ID, PRACTICE_ID } from "./ids";
export { DRAFT_ID, ESPN_FEED_ID, PRACTICE_ID };
import { encodeHello, parseMessage, type ChannelMessage, type Hello } from "./messages";

/** The pick hint, as the server expects it. */
export const PICK_SEEN = '{"kind":"pickSeen"}';
export const PAGE_HIDDEN = '{"kind":"hidden"}';
export const PAGE_SHOWN = '{"kind":"shown"}';
/** The least time between two hints: the server takes one a second. */
export const HINT_MIN_MS = 1_000;

/** What `WebSocket` gives us; tests pass their own. */
export interface SocketLike {
  onopen: ((event: unknown) => void) | null;
  onmessage: ((event: { data: unknown }) => void) | null;
  onclose: ((event: { code: number; reason: string }) => void) | null;
  onerror: ((event: unknown) => void) | null;
  send(data: string): void;
  close(code?: number, reason?: string): void;
}

export interface Timers {
  set(callback: () => void, ms: number): unknown;
  clear(handle: unknown): void;
  /** Milliseconds from any fixed point; only differences are used. */
  now(): number;
  /** The same by the wall clock, which goes on while a phone sleeps (`Date.now` unless
   * a test gives its own). */
  wall?(): number;
}

export type StopReason =
  /** The draft is over; the final board was sent. */
  | "finished"
  /** Missing or wrong API token. */
  | "unauthorized"
  /** No such draft, or no team in that slot. */
  | "notFound"
  /** The server refused what this client sent: a bug here, or a server too old/new. */
  | "refused"
  /** Too many tries in a row without a word from the server. */
  | "gaveUp"
  /** `stop()` was called. */
  | "stopped"
  /** There is no usable server address yet. Never set by `ChannelClient`: whoever
   * would have created one says so in its place. */
  | "unconfigured"
  /** The extension was updated under an open page, which must be loaded again.
   * Never set by `ChannelClient` either. */
  | "reload";

export type ChannelStatus =
  | { readonly phase: "idle" }
  | { readonly phase: "connecting"; readonly attempt: number }
  | { readonly phase: "open" }
  | {
      readonly phase: "waiting";
      readonly attempt: number;
      readonly retryInMs: number;
      readonly why: string;
      /** The websocket's close code, when it closed (1006: never connected). */
      readonly code?: number;
    }
  | { readonly phase: "stopped"; readonly reason: StopReason; readonly detail: string };

export interface ChannelOptions {
  /** The server, e.g. `https://example.up.railway.app` or `http://127.0.0.1:8000`. */
  readonly baseUrl: string;
  readonly draftId: string;
  readonly hello: Hello;
  readonly onMessage: (message: ChannelMessage) => void;
  readonly onStatus: (status: ChannelStatus) => void;
  /** Told about messages that were dropped (bad shape, unknown type). For logging. */
  readonly onProblem?: (problem: string) => void;
  readonly createSocket?: (url: string) => SocketLike;
  readonly timers?: Timers;
  /** 0 <= x < 1. */
  readonly random?: () => number;
  readonly connectSeconds?: number;
  readonly maxFailures?: number;
  readonly stableSeconds?: number;
  readonly giveUpSeconds?: number;
}

/** A Sleeper draft id, an ESPN feed id or a practice draft's id: what a channel can
 * follow. */
export function isFollowable(id: string): boolean {
  return DRAFT_ID.test(id) || ESPN_FEED_ID.test(id) || PRACTICE_ID.test(id);
}

/** The channel's address for a draft. Throws on anything that is not a server URL
 * and a numeric draft id, so nothing a page hands us can change where we connect. */
export function channelUrl(baseUrl: string, draftId: string): string {
  if (!isFollowable(draftId)) {
    throw new RangeError("a draft id is a number (Sleeper), an ESPN feed id or a practice id");
  }
  let url: URL;
  try {
    url = new URL(baseUrl);
  } catch {
    throw new RangeError("the server address is not a URL");
  }
  if (url.protocol !== "https:" && url.protocol !== "http:") {
    throw new RangeError("the server address must start with https:// or http://");
  }
  if (url.username !== "" || url.password !== "") {
    throw new RangeError("the server address must not hold a name or password");
  }
  const scheme = url.protocol === "https:" ? "wss:" : "ws:";
  const path = url.pathname.replace(/\/+$/, "");
  const route = ESPN_FEED_ID.test(draftId)
    ? `api/v1/espn/feeds/${draftId}`
    : PRACTICE_ID.test(draftId)
      ? `api/v1/practice/drafts/${draftId}`
      : `api/v1/sleeper/drafts/${draftId}`;
  return `${scheme}//${url.host}${path}/${route}/channel`;
}

type Plan =
  | { readonly kind: "stop"; readonly reason: StopReason }
  | { readonly kind: "retry"; readonly wait: "soon" | "minute" | "backoff" };

/** What to do after the server (or the network) closed the socket. The codes are the
 * table in backend/README.md, "The live channel". */
export function planFor(code: number): Plan {
  switch (code) {
    case 1000:
      return { kind: "stop", reason: "finished" };
    case 4401:
      return { kind: "stop", reason: "unauthorized" };
    case 4404:
      return { kind: "stop", reason: "notFound" };
    case 1008:
    case 1009:
    case 4400:
      return { kind: "stop", reason: "refused" };
    case 1001:
    case 1012:
    case 4000:
      return { kind: "retry", wait: "soon" };
    case 4429:
      return { kind: "retry", wait: "minute" };
    default:
      // 4503 (the draft can't be read right now), 4408 (our hello was late), 1006
      // (the network dropped) and anything we have not met.
      return { kind: "retry", wait: "backoff" };
  }
}

const SOON_MS = 2_000;
const MINUTE_MS = 60_000;
const BACKOFF_START_MS = 1_000;
const BACKOFF_MAX_MS = 30_000;
/** For the first `QUICK_RETRY_WINDOW_MS` of trouble the wait is capped here instead
 * (before the jitter): a network blip or a server restart mid-draft is usually over in
 * seconds, and on the clock 19 s is most of the pick. After the window the cap is
 * `BACKOFF_MAX_MS`, so a server that stays down is not hit every 5 seconds all day. */
export const QUICK_RETRY_MAX_MS = 5_000;
export const QUICK_RETRY_WINDOW_MS = 3 * 60_000;

const realTimers: Timers = {
  set: (callback, ms) => setTimeout(callback, ms),
  clear: (handle) => clearTimeout(handle as ReturnType<typeof setTimeout>),
  now: () => performance.now(),
};

/** The least time between two `retry()` calls that are acted on. */
export const RETRY_MIN_MS = 3_000;
/** Beats heard missing before a connection counts as gone. */
export const QUIET_BEATS = 3;
/** ... and never less than this, however short the server's beat. */
export const QUIET_MIN_MS = 15_000;
/** The longest a server's beat is believed (a longer one would leave a dead connection
 * unnoticed for minutes). */
const BEAT_MAX_SECONDS = 60;
/** Looked at again: a beat may be this late before the connection counts as gone. */
export const LOOK_LATE_MS = 1_000;
/** ... and what arrived meanwhile has this long to be read first. */
export const LOOK_MIN_MS = 700;

export class ChannelClient {
  private readonly url: string;
  private readonly helloText: string;
  private readonly timers: Timers;
  private readonly random: () => number;
  private readonly connectMs: number;
  private readonly maxFailures: number;
  private socket: SocketLike | null = null;
  private timer: unknown = null;
  private readonly stableMs: number;
  /** Tries in a row that did not hold (see the top of this file). */
  private failures = 0;
  private heard = false;
  private retriedAt: number | null = null;
  private heardAt = 0;
  private current: ChannelStatus = { phase: "idle" };
  private takesHints = false;
  /** Set while this connection's server is told when the page is hidden or shown. */
  private forget: (() => void) | null = null;
  private hintedAt: number | null = null;
  private readonly giveUpMs: number;
  /** When the tries that have not held began (null: the last one held). */
  private troubleSince: number | null = null;
  /** Hearing nothing for this long means the connection is gone (null: the server
   * sends no beats, so silence means nothing). */
  private quietMs: number | null = null;
  private quietTimer: unknown = null;
  private beatMs = 0;
  /** When the last message came, by the wall clock. */
  private lastHeard = 0;

  constructor(private readonly options: ChannelOptions) {
    this.url = channelUrl(options.baseUrl, options.draftId);
    this.helloText = encodeHello(options.hello);
    this.timers = options.timers ?? realTimers;
    this.random = options.random ?? Math.random;
    this.connectMs = (options.connectSeconds ?? 10) * 1000;
    this.maxFailures = options.maxFailures ?? 12;
    this.stableMs = (options.stableSeconds ?? 30) * 1000;
    this.giveUpMs = (options.giveUpSeconds ?? 30 * 60) * 1000;
    if (
      !(this.connectMs > 0) ||
      !(this.maxFailures >= 1) ||
      !(this.stableMs >= 0) ||
      !(this.giveUpMs >= 0)
    ) {
      throw new RangeError(
        "connectSeconds, maxFailures, stableSeconds and giveUpSeconds must be positive",
      );
    }
  }

  get status(): ChannelStatus {
    return this.current;
  }

  /** Connect. Does nothing if already connecting, open or waiting to retry. */
  start(): void {
    if (this.current.phase !== "idle" && this.current.phase !== "stopped") return;
    this.failures = 0;
    this.troubleSince = null;
    this.open();
  }

  /** The browser says the network is back, or the page is looked at again: try now
   * instead of waiting out the back-off, or start again if it had given up. An open
   * channel stays, but has to say something soon (`doubt`). */
  online(): void {
    const phase = this.current.phase;
    if (phase === "waiting") {
      if (this.timer !== null) this.timers.clear(this.timer);
      this.timer = null;
      this.open();
    } else if (phase === "stopped" && this.current.reason === "gaveUp") {
      this.retry();
    } else if (phase === "open") {
      this.doubt();
    }
  }

  /** An open connection that may have died while nobody looked: it has one beat to show
   * that it is alive, not three, and is then made again without a wait. */
  private doubt(): void {
    const socket = this.socket;
    if (socket === null || this.quietMs === null) return;
    const silent = this.wall() - this.lastHeard;
    const left = Math.max(LOOK_MIN_MS, this.beatMs + LOOK_LATE_MS - silent);
    this.awaitWord(socket, Math.min(left, this.quietMs), true);
  }

  private wall(): number {
    return this.timers.wall?.() ?? Date.now();
  }

  /** The browser says the network is gone: drop an open or connecting channel and go
   * to waiting now, rather than showing "Live" until the silence is noticed (15 s). The
   * browser can be wrong about this; the retries then simply succeed. Does nothing when
   * already waiting, stopped or idle. */
  offline(): void {
    const phase = this.current.phase;
    if (phase !== "open" && phase !== "connecting") return;
    this.drop();
    this.afterClose(1006, "the network went offline");
  }

  /** Try again now: after it gave up, or to skip the wait before the next try.
   * Asked again within `RETRY_MIN_MS` it does nothing: a retry starts the count of
   * failed tries afresh, so without this a caller in a loop would get round the
   * back-off and the giving up. */
  retry(): void {
    const now = this.timers.now();
    if (this.retriedAt !== null && now - this.retriedAt < RETRY_MIN_MS) return;
    this.retriedAt = now;
    this.drop();
    this.failures = 0;
    this.troubleSince = null;
    this.open();
  }

  /** Tell the server the draft page has just heard a pick, so it reads the picks now
   * rather than at its next poll. Sent only on an open channel to a server that says
   * it takes hints, and at most once per `HINT_MIN_MS` (the server's own pace, so it
   * never has a reason to ignore one). True if it was sent. */
  pickSeen(): boolean {
    const socket = this.socket;
    if (socket === null || this.current.phase !== "open" || !this.takesHints) return false;
    const now = this.timers.now();
    if (this.hintedAt !== null && now - this.hintedAt < HINT_MIN_MS) return false;
    try {
      socket.send(PICK_SEEN);
    } catch {
      return false; // the close that follows is handled where it lands
    }
    this.hintedAt = now;
    return true;
  }

  /** Keep the server told whether the page is on the screen (not where there is no
   * page, as in the extension's background). */
  private tellVisibility(socket: SocketLike): void {
    if (this.forget !== null || typeof document === "undefined") return;
    const say = (hidden: boolean): void => {
      if (this.socket !== socket) return;
      try {
        socket.send(hidden ? PAGE_HIDDEN : PAGE_SHOWN);
      } catch {
        // the close that follows is handled where it lands
      }
    };
    const changed = (): void => say(document.visibilityState === "hidden");
    document.addEventListener("visibilitychange", changed);
    this.forget = () => document.removeEventListener("visibilitychange", changed);
    if (document.visibilityState === "hidden") say(true);
  }

  private forgetVisibility(): void {
    this.forget?.();
    this.forget = null;
  }

  /** Close for good (until `start()`). */
  stop(): void {
    if (this.current.phase === "idle") return;
    this.drop();
    this.set({ phase: "stopped", reason: "stopped", detail: "" });
  }

  /** Say the new status. False when the listener moved the client on from inside the
   * call (the extension stops it there when the page it reports to has gone): the
   * caller must then leave things as the listener left them. */
  private set(status: ChannelStatus): boolean {
    this.current = status;
    this.options.onStatus(status);
    return this.current === status;
  }

  /** Let go of the socket and any timer without reacting to what they do next. */
  private drop(): void {
    this.forgetVisibility();
    if (this.timer !== null) this.timers.clear(this.timer);
    this.timer = null;
    this.stopListening();
    const socket = this.socket;
    this.socket = null;
    if (socket !== null) {
      socket.onopen = socket.onmessage = socket.onclose = socket.onerror = null;
      try {
        socket.close(1000, "");
      } catch {
        // Already closed, or never opened: either way it is gone.
      }
    }
  }

  /** Stop counting the silence. */
  private stopListening(): void {
    if (this.quietTimer !== null) this.timers.clear(this.quietTimer);
    this.quietTimer = null;
  }

  /** Something came: start counting the silence again (if the server beats). */
  private listen(socket: SocketLike): void {
    this.stopListening();
    this.lastHeard = this.wall();
    if (this.quietMs !== null) this.awaitWord(socket, this.quietMs, false);
  }

  /** The connection counts as gone unless something comes within `ms`. */
  private awaitWord(socket: SocketLike, ms: number, atOnce: boolean): void {
    this.stopListening();
    this.quietTimer = this.timers.set(() => {
      this.quietTimer = null;
      if (this.socket !== socket) return;
      this.drop();
      this.afterClose(1006, "the server went quiet");
      if (atOnce) this.online();
    }, ms);
  }

  private open(): void {
    this.heard = false;
    this.takesHints = false;
    this.quietMs = null;
    if (!this.set({ phase: "connecting", attempt: this.failures + 1 })) return;
    let socket: SocketLike;
    try {
      const create = this.options.createSocket ?? ((url) => new WebSocket(url) as SocketLike);
      socket = create(this.url);
    } catch (error) {
      this.afterClose(1006, error instanceof Error ? error.message : "could not connect");
      return;
    }
    this.socket = socket;
    this.timer = this.timers.set(() => {
      this.timer = null;
      if (this.socket !== socket) return;
      this.drop();
      this.afterClose(1006, "the server did not answer");
    }, this.connectMs);
    socket.onopen = () => {
      if (this.socket !== socket) return;
      try {
        socket.send(this.helloText);
      } catch {
        this.drop();
        this.afterClose(1006, "the connection dropped");
      }
      // Still "connecting" until the server's first message: an open socket only
      // proves that something is listening, not that it took our hello.
    };
    socket.onmessage = (event) => {
      if (this.socket !== socket) return;
      const result = parseMessage(event.data);
      if (!result.ok) {
        this.options.onProblem?.(
          result.unknownType !== undefined
            ? `ignored a message of unknown type "${result.unknownType}"`
            : result.problem,
        );
        return;
      }
      if (result.repaired !== undefined) {
        this.options.onProblem?.(`left out of a message: ${result.repaired.join("; ")}`);
      }
      if (!this.heard) {
        this.heard = true;
        this.heardAt = this.timers.now();
        if (this.timer !== null) this.timers.clear(this.timer);
        this.timer = null;
        if (!this.set({ phase: "open" })) return;
      }
      if (result.message.type === "live") {
        this.takesHints = result.message.takesHints === true;
        if (result.message.takesVisibility === true) this.tellVisibility(socket);
        this.quietMs = quietFor(result.message.beatSeconds);
        this.beatMs = beatFor(result.message.beatSeconds);
      }
      this.listen(socket);
      if (result.message.type === "beat") return; // only says the connection is alive
      this.options.onMessage(result.message);
    };
    socket.onerror = () => {
      // A close always follows; that is where we react.
    };
    socket.onclose = (event) => {
      if (this.socket !== socket) return;
      this.socket = null;
      this.forgetVisibility();
      if (this.timer !== null) this.timers.clear(this.timer);
      this.timer = null;
      this.stopListening();
      socket.onopen = socket.onmessage = socket.onclose = socket.onerror = null;
      const code = typeof event.code === "number" ? event.code : 1006;
      const reason = typeof event.reason === "string" ? event.reason.slice(0, 200) : "";
      this.afterClose(code, reason);
    };
  }

  /** The wait after a drop, before the jitter, by what the close code asked for. */
  private waitBase(wait: "soon" | "minute" | "backoff", code: number, now: number): number {
    if (wait === "soon") return SOON_MS;
    if (wait === "minute") return MINUTE_MS;
    // A server that is up but can't read the draft (4503) is not helped by being asked
    // every 5 seconds: it keeps the ordinary back-off.
    const recent = this.troubleSince !== null && now - this.troubleSince < QUICK_RETRY_WINDOW_MS;
    const quick = recent && code !== 4503;
    const cap = quick ? QUICK_RETRY_MAX_MS : BACKOFF_MAX_MS;
    return Math.min(cap, BACKOFF_START_MS * 2 ** Math.max(0, this.failures - 1));
  }

  private afterClose(code: number, reason: string): void {
    const plan = planFor(code);
    if (plan.kind === "stop") {
      this.set({ phase: "stopped", reason: plan.reason, detail: reason });
      return;
    }
    const now = this.timers.now();
    const held = this.heard && now - this.heardAt >= this.stableMs;
    this.failures = held ? 0 : this.failures + 1;
    this.heard = false;
    if (held || this.troubleSince === null) this.troubleSince = held ? null : now;
    if (
      this.failures >= this.maxFailures &&
      this.troubleSince !== null &&
      now - this.troubleSince >= this.giveUpMs
    ) {
      this.set({ phase: "stopped", reason: "gaveUp", detail: reason });
      return;
    }
    let base = this.waitBase(plan.wait, code, now);
    // A connection that held and then dropped is retried at once-ish, but never
    // faster than the "soon" pace.
    if (held) base = Math.max(base, SOON_MS);
    // Between 75% and 125% of the base.
    const jitter = Math.min(Math.max(this.random(), 0), 1);
    const wait = Math.round(base * (0.75 + 0.5 * jitter));
    const status: ChannelStatus = {
      phase: "waiting",
      attempt: this.failures + 1,
      retryInMs: wait,
      why: reason,
      code,
    };
    if (!this.set(status)) return;
    this.timer = this.timers.set(() => {
      this.timer = null;
      this.open();
    }, wait);
  }
}

/** How long a connection to a server that beats every `beatSeconds` may be silent;
 * null when the server says nothing of beats (an older one: it sends none). */
export function quietFor(beatSeconds: unknown): number | null {
  const beat = beatFor(beatSeconds);
  return beat === 0 ? null : Math.max(QUIET_MIN_MS, QUIET_BEATS * beat);
}

/** The server's beat in milliseconds, 0 when it sends none. */
function beatFor(beatSeconds: unknown): number {
  if (typeof beatSeconds !== "number" || !(beatSeconds > 0)) return 0;
  return Math.min(beatSeconds, BEAT_MAX_SECONDS) * 1000;
}
