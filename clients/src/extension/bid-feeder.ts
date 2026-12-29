/**
 * The extension's Sleeper feeder, with an auction's bids read quickly.
 *
 * The draft page's socket hears a bid as it hears a pick (the message holds `pick_no`),
 * which reads the picks and not the draft, where the bid is. This adds reads of the draft
 * on a timer of their own, and leaves the feeder's reads of the picks exactly as they are:
 * no pick is read or posted later because of a bid. The draft page's own feed doesn't
 * need any of it, so it is kept out of what that page downloads.
 */
import { SLEEPER_API } from "../core/auction-block";
import {
  AUCTION_EVERY_MS,
  FEED_TIMEOUT_MS,
  MAX_FEED_CHARS,
  SleeperFeeder,
  type FeedDeps,
  type FeedFetch,
} from "../core/sleeper-feed";

/** The draft is read for a bid at most this often. */
export const BID_GAP_MS = 1_000;
/** A bid's draft waits this long for the feeder's own post, then goes by itself. */
export const BID_HOLD_MS = 200;

type Reply = Awaited<ReturnType<FeedFetch>>;
type Init = Parameters<FeedFetch>[1];
type Json = Record<string, unknown>;

function asObject(text: string): Json | null {
  try {
    const parsed = JSON.parse(text) as unknown;
    return typeof parsed === "object" && parsed !== null && !Array.isArray(parsed)
      ? (parsed as Json)
      : null;
  } catch {
    return null;
  }
}

/** Watches what the feeder reads and posts, and reads an auction's draft for bids. */
class Bids {
  private on = false;
  private auction = false;
  /** When the draft was last asked for, and how often: an answer to an older ask is dropped. */
  private askedAt = -Infinity;
  private asks = 0;
  /** A bid was heard that no read asked for yet covers. */
  private heard = false;
  /** The last read or post failed: the feeder's own tries decide when to go on. */
  private troubled = false;
  /** The last read of the draft failed (a post going through says nothing about that). */
  private draftFailed = false;
  private timer: unknown = null;
  private hold: unknown = null;
  /** A draft read for a bid and not yet posted, and the last post's picks and address. */
  private held: Json | undefined;
  private last: { readonly url: string; readonly init: Init; readonly picks: unknown } | null =
    null;
  private readonly draftUrl: string;

  constructor(
    private readonly deps: FeedDeps,
    draftId: string,
  ) {
    this.draftUrl = `${SLEEPER_API}/draft/${draftId}?`;
  }

  /** The `fetch` the feeder is given. Picks pass through untouched. */
  readonly fetch: FeedFetch = async (url, init) => {
    if (init.method === "POST") return this.post(url, init);
    if (!url.startsWith(this.draftUrl)) return this.deps.fetch(url, init);
    const ask = this.ask();
    const reply = await this.deps.fetch(url, init);
    const text = await reply.text();
    if (ask === this.asks) this.note(reply.ok ? asObject(text) : null);
    return { ok: reply.ok, status: reply.status, text: () => Promise.resolve(text) };
  };

  start(): void {
    this.on = true;
    if (this.auction) this.arm(AUCTION_EVERY_MS);
  }

  stop(): void {
    this.on = false;
    this.disarm();
    this.drop();
  }

  hear(): void {
    if (!this.auction) return;
    this.heard = true;
    this.arm(BID_GAP_MS);
  }

  private ask(): number {
    this.askedAt = this.deps.now();
    this.heard = false;
    this.drop(); // older than what is being asked for
    return ++this.asks;
  }

  /** What the draft said. An auction's is due again AUCTION_EVERY_MS after it was asked
   * for, however the picks' reads have moved. */
  private note(draft: Json | null): void {
    this.draftFailed = draft === null;
    if (draft === null) return;
    this.auction = draft.type === "auction" && draft.status !== "complete";
    if (!this.auction) this.disarm();
    else if (this.on) this.arm(this.heard ? BID_GAP_MS : AUCTION_EVERY_MS);
  }

  private disarm(): void {
    if (this.timer !== null) this.deps.clearTimeout(this.timer);
    this.timer = null;
  }

  private drop(): void {
    if (this.hold !== null) this.deps.clearTimeout(this.hold);
    this.hold = null;
    this.held = undefined;
  }

  /** Try `gap` ms after the draft was last asked for. */
  private arm(gap: number): void {
    if (!this.on) return;
    this.disarm();
    const wait = Math.max(0, this.askedAt + gap - this.deps.now());
    this.timer = this.deps.setTimeout(() => {
      this.timer = null;
      void this.read();
    }, wait);
  }

  private async read(): Promise<void> {
    const age = this.deps.now() - this.askedAt;
    // (A bid's timer may find that the feeder has read the draft meanwhile.)
    if (this.troubled || this.draftFailed || (!this.heard && age < AUCTION_EVERY_MS)) return;
    if (age < BID_GAP_MS) {
      this.arm(BID_GAP_MS);
      return;
    }
    const ask = this.ask();
    const draft = await this.readDraft();
    if (!this.on || ask !== this.asks) return;
    this.note(draft);
    if (draft === null) return;
    this.held = draft;
    this.hold = this.deps.setTimeout(() => {
      this.hold = null;
      void this.send();
    }, BID_HOLD_MS);
  }

  private async readDraft(): Promise<Json | null> {
    try {
      const signal = AbortSignal.timeout(FEED_TIMEOUT_MS);
      const url = `${this.draftUrl}_=${this.deps.now()}`;
      const reply = await this.deps.fetch(url, { method: "GET", signal });
      const text = await reply.text();
      return reply.ok && text.length <= MAX_FEED_CHARS ? asObject(text) : null;
    } catch {
      return null;
    }
  }

  /** The held draft by itself, with the picks the server already has. */
  private async send(): Promise<void> {
    const last = this.last;
    if (last === null || this.held === undefined || this.troubled) return;
    const body = JSON.stringify({ picks: last.picks, draft: this.held });
    this.held = undefined;
    try {
      const signal = AbortSignal.timeout(FEED_TIMEOUT_MS);
      await (await this.deps.fetch(last.url, { ...last.init, body, signal })).text();
    } catch {
      // The feeder's next post says how the server is.
    }
  }

  /** The feeder's post, with a held draft added if it brings none. */
  private async post(url: string, init: Init): Promise<Reply> {
    const body = asObject(init.body ?? "");
    let sent = init;
    if (body === null || !("picks" in body)) {
      this.troubled = true; // the notice that Sleeper cannot be read
    } else {
      if (body.draft === undefined && this.held !== undefined) {
        sent = { ...init, body: JSON.stringify({ ...body, draft: this.held }) };
      }
      this.drop();
      this.last = { url, init, picks: body.picks };
    }
    try {
      const reply = await this.deps.fetch(url, sent);
      this.troubled = !reply.ok || body === null || !("picks" in body);
      return reply;
    } catch (error) {
      this.troubled = true;
      throw error;
    }
  }
}

/** The `SleeperFeeder` the extension uses. */
export class BidFeeder extends SleeperFeeder {
  private readonly bids: Bids;

  constructor(deps: FeedDeps, draftId: string, onState?: (state: string) => void) {
    const bids = new Bids(deps, draftId);
    super({ ...deps, fetch: bids.fetch }, draftId, onState);
    this.bids = bids;
  }

  override start(): void {
    super.start();
    this.bids.start();
  }

  override stop(): void {
    super.stop();
    this.bids.stop();
  }

  /** An offer's second message is not a pick: it is the hint that the bid can be read. */
  override draftSeen(): void {
    super.draftSeen();
    if (!this.ended) this.bids.hear();
  }

  override pickSeen(): void {
    super.pickSeen();
    if (!this.ended) this.bids.hear();
  }
}
