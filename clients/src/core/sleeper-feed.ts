/**
 * Reading a Sleeper draft in the person's own browser and handing it to the server.
 *
 * Sleeper limits how often one address may call its API. If the server read every
 * draft itself, the address of the server would be the limit (about seven drafts at
 * once). The extension is already on the draft page, so it reads the draft's picks
 * from Sleeper's public API, from the person's own address, and posts them to the server
 * (`POST /api/v1/sleeper/drafts/<id>/feed`). While they keep coming the server makes
 * almost no Sleeper calls for the draft; if they stop (the tab closes, the network
 * drops, an old server without the route) it reads the draft itself again.
 *
 * The draft goes with its traded picks now and then, and at once when the page says the
 * draft changed. The server takes neither as the board: what differs from what it has
 * only makes it read Sleeper itself.
 *
 * What is read is only what Sleeper's public API returns for the draft: no cookies, no
 * names of the person. The server treats it as untrusted all the same (it only adds
 * picks, and checks them against Sleeper itself every minute).
 */
import { SLEEPER_API } from "./auction-block";
import { DRAFT_ID } from "./ids";

/** Picks are sent this often even when nothing changed: the server counts a feed as
 * live for 30 s after its last one. */
export const HEARTBEAT_MS = 10_000;
/** The draft itself (status, and in an auction who is up for bids) this often... */
export const DRAFT_EVERY_MS = 30_000;
/** ... or this often in an auction, where the block changes by the second. */
export const AUCTION_EVERY_MS = 2_500;
/** After a pick the draft page heard, read again after these waits if it isn't there. */
export const FOLLOW_UP_MS = [600, 1_200] as const;
/** The least time between two early reads for a block change (one inside it is deferred to its end, not dropped). */
export const BLOCK_MIN_GAP_MS = 500;
/** The least time between two early reads of a draft that changed (one inside it is
 * deferred to its end, not dropped). */
export const DRAFT_SEEN_GAP_MS = 5_000;
/** The longest a read or a post may take. */
export const FEED_TIMEOUT_MS = 8_000;
/** The most of one Sleeper answer that is passed on (the server takes 1 MB). */
export const MAX_FEED_CHARS = 900_000;
/** After a refusal or a failure the next try waits this long (doubling, to the cap). */
export const RETRY_MS = 15_000;
export const MAX_RETRY_MS = 120_000;

/** The part of `fetch` that is used, for Sleeper (a GET) and the server (a POST). */
export type FeedFetch = (
  url: string,
  init: {
    method: "GET" | "POST";
    headers?: Record<string, string>;
    body?: string;
    signal: AbortSignal;
  },
) => Promise<{ readonly ok: boolean; readonly status: number; text(): Promise<string> }>;

export interface FeedDeps {
  /** Sends no cookies; for Sleeper's public API. */
  readonly fetch: FeedFetch;
  /** The server's address, already checked (no trailing slash). */
  readonly baseUrl: string;
  readonly token: string;
  readonly setTimeout: (callback: () => void, ms: number) => unknown;
  readonly clearTimeout: (handle: unknown) => void;
  readonly now: () => number;
}

/** The draft page's own times (the extension hears picks from the Sleeper page and keeps
 * to the slow ones above). Nothing tells our page of a pick, so it looks often while the
 * draft runs. While the draft runs and the page is in sight that is 28 calls a minute
 * from the person's address (picks every 2.5 s, the draft and its trades every 30 s).
 * Before the start and in a pause the draft itself is read as often as the picks, to
 * notice the start. */
export const PAGE_PACE = { runningMs: 2_500, hiddenMs: 5_000, waitingMs: 10_000 } as const;
/** A paced feeder gives up after this many tries in a row on which Sleeper could not be
 * read: the server reads the draft itself. */
export const PAGE_GIVE_UP = 3;

export interface Pace {
  /** Whether the page is out of sight. */
  readonly hidden: () => boolean;
}

type Json = Record<string, unknown>;

function isRecord(value: unknown): value is Json {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export class SleeperFeeder {
  private timer: unknown = null;
  private stopped = false;
  private busy = false;
  private again = false;
  private failures = 0;
  private lastDraftAt = -Infinity;
  private auction = false;
  private followUps: number[] = [];
  private lastCount = -1;
  /** Paced only: Sleeper's word for the draft's state at its last read. */
  private status: unknown = undefined;
  /** Paced only: what was last taken by the server, and when. */
  private sent: { readonly picks: string; readonly at: number } | null = null;
  /** Paced only: tries in a row on which Sleeper could not be read. */
  private unread = 0;
  /** Who Sleeper's draft said was up for bids at its last read. */
  private nominated: unknown = undefined;
  /** After the page heard a new player: who the draft named before; the draft is read
   * on every try until it names someone else, or the follow-ups run out. */
  private blockWatch: { readonly was: unknown } | null = null;
  private lastBlockReadAt = -Infinity;
  private blockDeferred = false;
  private lastDraftSeenAt = -Infinity;
  private draftSeenDeferred = false;
  private problem = "no try yet";
  private sleeperProblem = "Sleeper's picks were not a list";
  private serverProblem = "the server did not take the picks";
  /** The try in hand failed on Sleeper's side (not the server's). */
  private sleeperFailed = false;
  /** The server was told in this run of failures that Sleeper cannot be read from here. */
  private toldUnreadable = false;

  constructor(
    private readonly deps: FeedDeps,
    readonly draftId: string,
    /** Told when `state` changes (the diagnostics keep up with the feed). */
    private readonly onState?: (state: string) => void,
    /** The draft page's way: read often, post only what changed (and often enough that
     * the server counts the feed as live), stop when the draft is over or Sleeper
     * cannot be read. */
    private readonly pace?: Pace,
  ) {
    if (!DRAFT_ID.test(draftId)) throw new RangeError("a Sleeper draft id is a number");
  }

  /** How the last try went, in words for a bug report: "ok", or what failed. Holds no
   * address, id or key. */
  get state(): string {
    return this.problem;
  }

  private set lastProblem(value: string) {
    if (value === this.problem) return;
    this.problem = value;
    this.onState?.(value);
  }

  /** One read and post, now: the server should hear of the draft before the panel's
   * channel opens, so it counts as a fed draft from the start. True if it was taken. */
  async prime(): Promise<boolean> {
    return this.cycle();
  }

  /** Keep feeding until `stop`. */
  start(): void {
    if (this.stopped || this.timer !== null) return;
    this.schedule(this.nextWait());
  }

  stop(): void {
    this.stopped = true;
    if (this.timer !== null) this.deps.clearTimeout(this.timer);
    this.timer = null;
  }

  /** Stopped, by `stop` or (paced) by itself. */
  get ended(): boolean {
    return this.stopped;
  }

  /** Paced: the draft's last read said it is over. */
  get over(): boolean {
    return this.status === "complete";
  }

  /** The page is in sight or back on the network: read and post everything now. */
  lookNow(): void {
    if (this.stopped) return;
    this.failures = 0;
    this.unread = 0;
    this.sent = null;
    this.lastDraftAt = -Infinity;
    this.kick();
  }

  /** The draft page heard a pick: read now, and again shortly if it isn't there yet. */
  pickSeen(): void {
    if (this.stopped) return;
    this.followUps = [...FOLLOW_UP_MS];
    this.kick();
  }

  /** The page's socket heard a different player come up for bids (or the block
   * empty): read the picks and the draft now, and again shortly if the draft still
   * names the old player. At most two such reads a second (BLOCK_MIN_GAP_MS), none while backing off. */
  blockSeen(): void {
    if (this.stopped || this.failures > 0) return;
    const now = this.deps.now();
    const wait = BLOCK_MIN_GAP_MS - (now - this.lastBlockReadAt);
    if (wait > 0) {
      // Too soon after the last early read (a sale's empty block, then the next player
      // a moment later): read once when the gap is over, whoever is up by then.
      if (!this.blockDeferred) {
        this.blockDeferred = true;
        this.deps.setTimeout(() => {
          this.blockDeferred = false;
          this.blockSeen();
        }, wait);
      }
      return;
    }
    this.lastBlockReadAt = now;
    this.blockWatch = { was: this.nominated };
    this.followUps = [...FOLLOW_UP_MS];
    this.kick();
  }

  /** The page's socket sent a new copy of the draft (a pause, a trade, the order):
   * read it and its traded picks now. At most one such read in DRAFT_SEEN_GAP_MS, none
   * while backing off, and none in an auction, whose draft is read every couple of
   * seconds anyway. */
  draftSeen(): void {
    if (this.stopped || this.auction || this.failures > 0) return;
    const now = this.deps.now();
    const wait = DRAFT_SEEN_GAP_MS - (now - this.lastDraftSeenAt);
    if (wait > 0) {
      if (!this.draftSeenDeferred) {
        this.draftSeenDeferred = true;
        this.deps.setTimeout(() => {
          this.draftSeenDeferred = false;
          this.draftSeen();
        }, wait);
      }
      return;
    }
    this.lastDraftSeenAt = now;
    this.lastDraftAt = -Infinity; // due at once
    this.kick();
  }

  private kick(): void {
    if (this.busy) {
      this.again = true;
      return;
    }
    this.restart(0);
  }

  private restart(ms: number): void {
    if (this.timer !== null) this.deps.clearTimeout(this.timer);
    this.timer = null;
    this.schedule(ms);
  }

  private schedule(ms: number): void {
    if (this.stopped) return;
    this.timer = this.deps.setTimeout(() => {
      this.timer = null;
      void this.run();
    }, ms);
  }

  private async run(): Promise<void> {
    await this.cycle();
    if (this.stopped) return;
    const wait = this.again ? 0 : this.nextWait();
    this.again = false;
    this.schedule(wait);
  }

  private nextWait(): number {
    if (this.failures > 0) return Math.min(RETRY_MS * 2 ** (this.failures - 1), MAX_RETRY_MS);
    const next = this.followUps.shift();
    if (next !== undefined) return next;
    if (this.pace !== undefined) return this.pacedWait(this.pace);
    return this.auction ? AUCTION_EVERY_MS : HEARTBEAT_MS;
  }

  private pacedWait(pace: Pace): number {
    if (this.status !== "drafting") return PAGE_PACE.waitingMs;
    return pace.hidden() ? PAGE_PACE.hiddenMs : PAGE_PACE.runningMs;
  }

  /** How long until the draft itself is read again. */
  private draftEvery(): number {
    if (this.pace !== undefined && this.status !== "drafting") return PAGE_PACE.waitingMs;
    return this.auction ? AUCTION_EVERY_MS : DRAFT_EVERY_MS;
  }

  private async cycle(): Promise<boolean> {
    if (this.busy) return false;
    this.busy = true;
    this.sleeperFailed = false;
    try {
      const picks = await this.readSleeper(`/draft/${this.draftId}/picks`);
      if (!Array.isArray(picks)) {
        this.sleeperFailed = true; // JSON that is no list (null, an error body) is no read
        return this.fail(this.sleeperProblem);
      }
      const [draft, traded] = await this.readDraftIfDue(picks);
      if (this.blockWatch !== null && this.followUps.length === 0) this.blockWatch = null;
      // The pick is in. (Not while a new player is awaited: a sale in the picks does not
      // show that the draft already names him.)
      if (picks.length > this.lastCount && this.blockWatch === null) this.followUps = [];
      this.lastCount = picks.length;
      this.sleeperFailed = false; // the picks were read; what fails now is the server
      this.unread = 0;
      const taken = await this.postIfNews(picks, draft, traded);
      if (taken) {
        this.failures = 0;
        this.toldUnreadable = false;
        this.lastProblem = "ok";
      } else {
        this.failures = Math.min(this.failures + 1, 5);
        this.lastProblem = this.serverProblem;
      }
      return taken;
    } catch (error) {
      return this.fail(describeFailure(error, "could not read Sleeper or reach the server"));
    } finally {
      this.busy = false;
    }
  }

  /** `post`, but a paced feeder keeps quiet while there is nothing new and the server
   * heard from it lately. A finished draft is posted once more and ends the feeding. */
  private async postIfNews(picks: unknown[], draft: unknown, traded: unknown): Promise<boolean> {
    if (this.pace === undefined) return this.post(picks, draft, traded);
    const text = JSON.stringify(picks);
    const now = this.deps.now();
    const sent = this.sent;
    // A pick before the start was seen: the draft has begun, so read it on the next try.
    if (this.status !== "drafting" && sent !== null && sent.picks !== text) {
      this.lastDraftAt = -Infinity;
    }
    const quiet = draft === undefined && sent?.picks === text && now - sent.at < HEARTBEAT_MS - 100;
    if (quiet) return true;
    const taken = await this.post(picks, draft, traded);
    if (taken) this.sent = { picks: text, at: now };
    if (this.over) this.stop();
    return taken;
  }

  /** The draft itself, when it is due (or a sale or a new player on the block asks for
   * it), with its traded picks: both go with the picks. Each is undefined when not
   * read or not of the right shape. */
  private async readDraftIfDue(picks: unknown[]): Promise<[unknown, unknown]> {
    const now = this.deps.now();
    const every = this.draftEvery();
    // An auction's sale: the server looks for it when the draft says one happened,
    // so the draft goes with these picks, not at its own next turn.
    const sold = this.auction && this.lastCount >= 0 && picks.length > this.lastCount;
    const notDue = !sold && this.blockWatch === null && now - this.lastDraftAt < every - 100;
    if (notDue) return [undefined, undefined];
    // Together, so a trade doesn't wait for the draft. (An auction has no pick order.)
    const trades = this.auction ? Promise.resolve(undefined) : this.readTraded();
    const read = await this.readSleeper(`/draft/${this.draftId}`);
    const traded = await trades;
    if (!isRecord(read)) return [undefined, undefined];
    this.lastDraftAt = now;
    this.auction = read.type === "auction";
    this.status = read.status;
    this.noteBlock(read);
    return [read, traded];
  }

  /** The draft's traded picks, or undefined: a failure here never holds up the picks,
   * so it is not counted (the next read of the draft tries again). */
  private async readTraded(): Promise<unknown> {
    try {
      const reply = await this.fromSleeper(`/draft/${this.draftId}/traded_picks`);
      if (!reply.ok) return undefined;
      const text = await reply.text();
      if (text.length > MAX_FEED_CHARS) return undefined;
      const parsed = JSON.parse(text) as unknown;
      return Array.isArray(parsed) ? parsed : undefined;
    } catch {
      return undefined;
    }
  }

  private fromSleeper(path: string): ReturnType<FeedFetch> {
    const signal = AbortSignal.timeout(FEED_TIMEOUT_MS);
    return this.deps.fetch(`${SLEEPER_API}${path}?_=${this.deps.now()}`, {
      method: "GET",
      signal,
    });
  }

  /** Remember who the draft names, and end the watch for a new player once it names
   * someone else or the follow-ups are used up. */
  private noteBlock(draft: Json): void {
    const meta = draft.metadata;
    const now = isRecord(meta) ? meta.nominated_player_id : undefined;
    const watch = this.blockWatch;
    this.nominated = now;
    if (watch === null) return;
    if (now !== watch.was) {
      this.followUps = []; // it has come
      this.blockWatch = null;
    } else if (this.followUps.length === 0) {
      this.blockWatch = null;
    }
  }

  private fail(problem: string): boolean {
    this.failures = Math.min(this.failures + 1, 5);
    this.lastProblem = problem;
    if (this.sleeperFailed) {
      this.tellUnreadable();
      if (this.pace !== undefined && ++this.unread >= PAGE_GIVE_UP) this.stop();
    }
    return false;
  }

  /** Sleeper could not be read from here, so the server should not go on trusting the
   * last feed for its full 30 s: it reads Sleeper itself now. Once per run of failures,
   * best effort; an older server refuses the body, which changes nothing. */
  private tellUnreadable(): void {
    if (this.toldUnreadable || this.stopped) return;
    this.toldUnreadable = true;
    void this.deps
      .fetch(this.feedUrl(), {
        method: "POST",
        headers: this.feedHeaders(),
        body: JSON.stringify({ unreadable: true }),
        signal: AbortSignal.timeout(FEED_TIMEOUT_MS),
      })
      .then(
        (reply) => reply.text().catch(() => ""),
        () => "",
      );
  }

  private feedUrl(): string {
    return `${this.deps.baseUrl}/api/v1/sleeper/drafts/${encodeURIComponent(this.draftId)}/feed`;
  }

  private feedHeaders(): Record<string, string> {
    return {
      "Content-Type": "application/json",
      ...(this.deps.token === "" ? {} : { Authorization: `Bearer ${this.deps.token}` }),
    };
  }

  private async readSleeper(path: string): Promise<unknown> {
    this.sleeperFailed = true; // until this read is known to have worked
    const reply = await this.fromSleeper(path);
    if (!reply.ok) {
      this.sleeperProblem = `Sleeper answered ${reply.status}`;
      return null;
    }
    const text = await reply.text();
    if (text.length > MAX_FEED_CHARS) {
      this.sleeperProblem = "Sleeper's answer was too large";
      return null;
    }
    try {
      const parsed = JSON.parse(text) as unknown;
      this.sleeperFailed = false;
      return parsed;
    } catch {
      this.sleeperProblem = "Sleeper's answer was not JSON";
      return null;
    }
  }

  private async post(picks: unknown[], draft: unknown, traded: unknown): Promise<boolean> {
    // (An undefined field is left out.)
    const body = JSON.stringify({ picks, draft, tradedPicks: traded });
    if (body.length > MAX_FEED_CHARS) return false;
    const reply = await this.deps.fetch(this.feedUrl(), {
      method: "POST",
      headers: this.feedHeaders(),
      body,
      signal: AbortSignal.timeout(FEED_TIMEOUT_MS),
    });
    if (!reply.ok) {
      this.serverProblem = `the server answered ${reply.status} to the feed`;
      return false;
    }
    try {
      const said = JSON.parse(await reply.text()) as unknown;
      const taken = isRecord(said) && said.taken === true;
      if (!taken) this.serverProblem = "the server did not take the picks (draft over?)";
      return taken;
    } catch {
      this.serverProblem = "the server's answer to the feed was not JSON";
      return false;
    }
  }
}

/** A thrown fetch error as a short phrase: its name only (a message may hold an address). */
function describeFailure(error: unknown, fallback: string): string {
  const name = error instanceof Error ? error.name : "";
  if (name === "TimeoutError" || name === "AbortError") return "timed out";
  if (name === "TypeError") return "network or CORS error (the browser blocked the request)";
  return fallback;
}
