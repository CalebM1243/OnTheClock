/**
 * What the page's content script and the extension's background worker say to each
 * other over one `chrome.runtime` port per draft page.
 *
 * The worker holds the server address, the access token and the websocket, and
 * passes on only what the panel shows. Nothing the content script handles holds the
 * token.
 */
import {
  SHARE_CARDS,
  SHARE_HOWS,
  readPageError,
  type PageError,
  type ShareCard,
  type ShareHow,
} from "../core/reports";
import type { AuctionOption, Presence } from "../core/api.gen";
import type { ChannelStatus } from "../core/channel";
import type { WorkerFacts } from "../core/diagnostics";
import { FIND_FROM, FIND_TO } from "../core/find-past";
import { isFollowable } from "../core/channel";
import type { ChannelMessage } from "../core/messages";
import { isPresence, type PresenceResult } from "../core/presence";
import type { PlayerTag } from "../core/tags";

export const PORT_NAME = "ontheclock-draft";

export type ToWorker =
  /** Follow this draft for the team in `slot` (null: the board only). Sent again
   * when the person picks another team. */
  | { readonly kind: "watch"; readonly draftId: string; readonly slot: number | null }
  | { readonly kind: "retry" }
  | { readonly kind: "openSettings" }
  /** Opens the Practice page in a new tab, going on by hand from the draft being
   * followed (its Sleeper draft id or ESPN feed id) for the team in `slot`. */
  | { readonly kind: "openPractice"; readonly draftId: string; readonly slot: number }
  /** The panel broke (#1345): the worker tells the server, adding the extension's version. */
  | { readonly kind: "pageError"; readonly report: PageError }
  /** A share card was shared, copied or saved (#1182): the worker counts it. */
  | { readonly kind: "shared"; readonly card: ShareCard; readonly how: ShareHow }
  /** Keeps the worker awake while a draft page is open; needs no answer. */
  | { readonly kind: "ping" }
  /** The page has just heard a pick: the server may read the picks now. */
  | { readonly kind: "pickSeen" }
  /** The page heard a different player come up for bids in a Sleeper auction (or the
   * block empty): the feeder may read the draft now. Goes to the feeder only. */
  | { readonly kind: "blockSeen" }
  /** The page heard the draft itself changed (see `sleeper-tap.ts`). */
  | { readonly kind: "draftSeen" }
  /** The browser says the network is back: try to connect now, not after the wait. */
  | { readonly kind: "online" }
  /** The browser says the network is gone: drop the connection now and show it. */
  | { readonly kind: "offline" }
  /** A typed name the sheet's first players don't hold, in the draft being watched.
   * Answered with a `found` message carrying the same `ask`. */
  | { readonly kind: "find"; readonly ask: number; readonly slot: number; readonly name: string }
  /** The person's word on who makes the picks of the team in `slot`, in the draft
   * being watched. Answered with a `presence` message. */
  | { readonly kind: "presence"; readonly slot: number; readonly presence: Presence };

export type ToPage =
  | { readonly kind: "status"; readonly status: ChannelStatus }
  | { readonly kind: "message"; readonly message: ChannelMessage }
  | { readonly kind: "presence"; readonly result: PresenceResult }
  /** The rows for a `find`; null when the server gave no answer. */
  | { readonly kind: "found"; readonly ask: number; readonly rows: readonly AuctionOption[] | null }
  /** For the "Copy diagnostics" text: the server's address (origin only) and how the
   * Sleeper feed went. Never the key. */
  | { readonly kind: "facts"; readonly facts: WorkerFacts }
  /** The person's prep-board tags on players, for the panel's badges. */
  | { readonly kind: "tags"; readonly tags: readonly PlayerTag[] };

/** The messages that carry nothing but their kind. */
const BARE = [
  "retry",
  "openSettings",
  "ping",
  "pickSeen",
  "blockSeen",
  "draftSeen",
  "online",
  "offline",
] as const;

/** Check a message from a page before acting on it. A content script runs in a page
 * we do not control, so the worker trusts nothing about what it is sent. */
export function readToWorker(value: unknown): ToWorker | null {
  if (typeof value !== "object" || value === null) return null;
  const message = value as Record<string, unknown>;
  const bare = BARE.find((kind) => kind === message.kind);
  if (bare !== undefined) return { kind: bare };
  switch (message.kind) {
    case "watch":
      return readWatch(message);
    case "openPractice":
      return readOpenPractice(message);
    case "presence":
      return readPresence(message);
    case "pageError":
    case "shared":
      return readReport(message);
    case "find":
      return readFind(message);
    default:
      return null;
  }
}

function readReport(message: Record<string, unknown>): ToWorker | null {
  if (message.kind === "pageError") {
    const report = readPageError(message.report);
    return report === null ? null : { kind: "pageError", report };
  }
  const card = SHARE_CARDS.find((name) => name === message.card);
  const how = SHARE_HOWS.find((name) => name === message.how);
  return card && how ? { kind: "shared", card, how } : null;
}

function isSlot(value: unknown): value is number {
  return Number.isInteger(value) && (value as number) >= 1 && (value as number) <= 64;
}

const PRACTICE_FROM = /^(\d{1,25}|espn-[0-9a-f]{32})$/;

function readOpenPractice(message: Record<string, unknown>): ToWorker | null {
  const { draftId, slot } = message;
  if (typeof draftId !== "string" || !PRACTICE_FROM.test(draftId) || !isSlot(slot)) return null;
  return { kind: "openPractice", draftId, slot };
}

function readWatch(message: Record<string, unknown>): ToWorker | null {
  const { draftId, slot } = message;
  if (typeof draftId !== "string" || !isFollowable(draftId)) return null;
  if (slot !== null && !isSlot(slot)) return null;
  return { kind: "watch", draftId, slot };
}

function readFind(message: Record<string, unknown>): ToWorker | null {
  const { ask, slot, name } = message;
  if (!Number.isInteger(ask) || !isSlot(slot)) return null;
  if (typeof name !== "string" || name.length < FIND_FROM || name.length > FIND_TO) return null;
  return { kind: "find", ask: ask as number, slot, name };
}

function readPresence(message: Record<string, unknown>): ToWorker | null {
  const { slot, presence } = message;
  if (!isSlot(slot) || !isPresence(presence)) return null;
  return { kind: "presence", slot, presence };
}
