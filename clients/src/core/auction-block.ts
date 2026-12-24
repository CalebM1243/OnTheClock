/**
 * The player on the block in a Sleeper auction: who is up for bids, the high bid,
 * which team holds it and when bidding ends.
 *
 * Sleeper keeps this in the draft's `metadata` (recorded from a live auction mock in
 * December 2026): `nominated_player_id`, `highest_offer`, `offering_slot`,
 * `nominating_slot`, `timer_end_at` and `last_action_at`. The draft page's socket
 * sends the whole draft again with every change (`draft_updated`,
 * `draft_updated_by_nomination`, `draft_updated_by_offer`, `draft_updated_by_pick`,
 * ...), and Sleeper's public `GET /v1/draft/<id>` returns the same draft. Between a
 * sale and the next nomination the metadata names no player.
 *
 * All of it comes from a page or the network, so every field is checked, and
 * anything unexpected reads as "nothing known" rather than as a wrong number.
 */
import type { AuctionBlockNow } from "./api.gen";
import { DRAFT_ID } from "./ids";
import { socketText } from "./sleeper";

export interface AuctionBlock {
  /** Sleeper's id of the player up for bids: digits, or a team's code for a defense. */
  readonly playerId: string;
  /** The high bid, in dollars. */
  readonly bid: number;
  /** The board column (draft slot) of the team holding the high bid. */
  readonly bidderSlot: number | null;
  /** The board column of the team that put him up. */
  readonly nominatorSlot: number | null;
  /** When bidding ends (epoch ms), as Sleeper set it. */
  readonly endsAt: number | null;
}

/** What the draft said about the block at one moment. */
export interface BlockNews {
  /** Nobody is up: a team is choosing whom to put up, or the draft isn't running. */
  readonly block: AuctionBlock | null;
  /** Sleeper's time for the action that left the block so (epoch ms, 0 when it gave
   * none). News arrives from two places, so the later of two wins. */
  readonly at: number;
  /** With nobody up: the board column of the team choosing whom to put up, when the
   * draft says; null (or absent) when it doesn't or somebody is up. */
  readonly nominatingSlot?: number | null;
}

/** The choosing team's slot as a news field: left out when there is none, as on any
 * news from before this was told. */
function choosing(slot: unknown): { nominatingSlot?: number } {
  return typeof slot === "number" ? { nominatingSlot: slot } : {};
}

/** The server's word on the block (the channel's `block` message, or `/block`),
 * which it reads from the same draft every couple of seconds: for the phone page, and
 * in the extension behind the page's own quicker word. */
export function blockFromServer(now: AuctionBlockNow): BlockNews {
  const at = now.at === null ? 0 : Date.parse(now.at);
  const { block } = now;
  const endsAt = block === null || block.endsAt === null ? null : Date.parse(block.endsAt);
  return {
    block:
      block === null
        ? null
        : {
            playerId: block.platformId,
            bid: block.bid,
            bidderSlot: block.bidderSlot,
            nominatorSlot: block.nominatorSlot,
            endsAt: endsAt !== null && Number.isFinite(endsAt) ? endsAt : null,
          },
    at: Number.isFinite(at) ? at : 0,
    ...choosing(block === null ? now.nominatingSlot : null),
  };
}

/** What the Sleeper page tap posts to the content script when the page's socket has
 * told it about the block in the draft it shows. */
export const SLEEPER_BLOCK = "ontheclock-sleeper-block";

export interface BlockMessage {
  readonly kind: typeof SLEEPER_BLOCK;
  readonly draftId: string;
  readonly news: BlockNews;
}

/** Sleeper's public API. Its draft is cached for up to 30 s; a new query skips that. */
export const SLEEPER_API = "https://api.sleeper.app/v1";
/** The most of the API's answer that is read: a draft is about 1.5 KB. */
export const MAX_DRAFT_CHARS = 64_000;
const READ_TIMEOUT_MS = 10_000;

const PLAYER_ID = /^[A-Za-z0-9]{1,12}$/;
const MAX_BID = 100_000;
const MAX_SLOT = 64;
const MAX_TIME = 8_640_000_000_000_000;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** A whole number from `min` to `max`, given as a number or as digits (Sleeper sends
 * most of these as strings). */
function wholeNumber(value: unknown, min: number, max: number): number | null {
  let n = Number.NaN;
  if (typeof value === "number") n = value;
  else if (typeof value === "string" && /^\d{1,16}$/.test(value)) n = Number(value);
  return Number.isInteger(n) && n >= min && n <= max ? n : null;
}

function isoTime(value: unknown): number | null {
  if (typeof value !== "string" || value.length > 40) return null;
  const ms = Date.parse(value);
  return Number.isFinite(ms) ? ms : null;
}

/**
 * The block as a Sleeper draft tells it (the page socket's or the public API's draft
 * object). Null when the object isn't the auction `draftId`, so it says nothing.
 */
export function blockFromDraft(draft: unknown, draftId: string): BlockNews | null {
  if (!isRecord(draft) || draft.draft_id !== draftId || draft.type !== "auction") return null;
  const meta = draft.metadata;
  if (!isRecord(meta)) return null;
  const at = wholeNumber(meta.last_action_at, 0, MAX_TIME) ?? 0;
  const playerId = meta.nominated_player_id;
  const bid = wholeNumber(meta.highest_offer, 0, MAX_BID);
  if (draft.status !== "drafting") return { block: null, at };
  if (typeof playerId !== "string" || !PLAYER_ID.test(playerId)) {
    // Nobody is up: Sleeper says whose turn it is to put someone up.
    return { block: null, at, ...choosing(wholeNumber(meta.nominating_slot, 1, MAX_SLOT)) };
  }
  if (bid === null) return { block: null, at };
  const block: AuctionBlock = {
    playerId,
    bid,
    bidderSlot: wholeNumber(meta.offering_slot, 1, MAX_SLOT),
    nominatorSlot: wholeNumber(meta.nominating_slot, 1, MAX_SLOT),
    endsAt: isoTime(meta.timer_end_at),
  };
  return { block, at };
}

/**
 * The block, when this message from the Sleeper page's socket is a new copy of the
 * auction `draftId`. Sleeper's socket speaks Phoenix's JSON frames:
 * `[join_ref, ref, topic, event, payload]`, here with topic `draft:<id>`.
 */
export function blockFromFrame(data: unknown, draftId: string): BlockNews | null {
  const text = socketText(data);
  if (text === null || !text.includes('"draft_updated')) return null;
  let frame: unknown;
  try {
    frame = JSON.parse(text);
  } catch {
    return null;
  }
  if (!Array.isArray(frame) || frame.length !== 5) return null;
  const [, , topic, event, payload] = frame as unknown[];
  if (topic !== `draft:${draftId}`) return null;
  if (typeof event !== "string" || !event.startsWith("draft_updated")) return null;
  return blockFromDraft(payload, draftId);
}

/** A slot in a posted message: a number in range, or null; `undefined` when neither. */
function postedSlot(value: unknown): number | null | undefined {
  if (value === null) return null;
  return typeof value === "number" ? (wholeNumber(value, 1, MAX_SLOT) ?? undefined) : undefined;
}

function postedTime(value: unknown): number | null | undefined {
  if (value === null) return null;
  return typeof value === "number" && Number.isFinite(value) ? value : undefined;
}

/** The block in a message posted across the page, checked field by field. Anything
 * in the page can post one, so `undefined` stands for "not a block". */
function readBlock(value: unknown): AuctionBlock | null | undefined {
  if (value === null) return null;
  if (!isRecord(value)) return undefined;
  const { playerId } = value;
  const bid = typeof value.bid === "number" ? wholeNumber(value.bid, 0, MAX_BID) : null;
  const bidderSlot = postedSlot(value.bidderSlot);
  const nominatorSlot = postedSlot(value.nominatorSlot);
  const endsAt = postedTime(value.endsAt);
  if (typeof playerId !== "string" || !PLAYER_ID.test(playerId) || bid === null) return undefined;
  if (bidderSlot === undefined || nominatorSlot === undefined || endsAt === undefined)
    return undefined;
  return { playerId, bid, bidderSlot, nominatorSlot, endsAt };
}

/** The tap's message about the block, or null for anything else. */
export function readBlockMessage(data: unknown): { draftId: string; news: BlockNews } | null {
  if (!isRecord(data) || data.kind !== SLEEPER_BLOCK) return null;
  const { draftId, news } = data;
  if (typeof draftId !== "string" || !DRAFT_ID.test(draftId) || !isRecord(news)) return null;
  const at = typeof news.at === "number" ? wholeNumber(news.at, 0, MAX_TIME) : null;
  const block = readBlock(news.block);
  const nominatingSlot = news.nominatingSlot === undefined ? null : postedSlot(news.nominatingSlot);
  if (at === null || block === undefined || nominatingSlot === undefined) return null;
  return { draftId, news: { block, at, ...choosing(block === null ? nominatingSlot : null) } };
}

/** Fetch as the content script has it; a parameter so the tests need no network. */
export type Fetcher = (url: string, init: RequestInit) => Promise<Response>;

/**
 * The draft from Sleeper's public API, fresh: what the panel shows before the page's
 * socket has said anything (the socket only sends changes). Null when Sleeper
 * doesn't answer with a draft.
 */
export async function readSleeperDraft(
  fetcher: Fetcher,
  draftId: string,
  now: number = Date.now(),
): Promise<unknown> {
  if (!DRAFT_ID.test(draftId)) return null;
  const response = await fetcher(`${SLEEPER_API}/draft/${draftId}?_=${now}`, {
    credentials: "omit",
    cache: "no-store",
    signal: AbortSignal.timeout(READ_TIMEOUT_MS),
  });
  if (!response.ok) return null;
  const text = await response.text();
  if (text.length > MAX_DRAFT_CHARS) return null;
  try {
    return JSON.parse(text) as unknown;
  } catch {
    return null;
  }
}
