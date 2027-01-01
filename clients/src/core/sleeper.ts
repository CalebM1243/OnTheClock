/** Finding a Sleeper draft's id in what a page or a person gives us. */
import { DRAFT_ID } from "./ids";

/** The draft a Sleeper page shows, from its address; null on any other page. */
export function draftIdFromUrl(href: string): string | null {
  let url: URL;
  try {
    url = new URL(href);
  } catch {
    return null;
  }
  if (url.hostname !== "sleeper.com" && url.hostname !== "sleeper.app") return null;
  const match = /^\/draft\/nfl\/(\d{1,25})(?:\/|$)/.exec(url.pathname);
  return match?.[1] ?? null;
}

/** What a person typed or pasted: a draft's link, or just its number. */
export function draftIdFromInput(text: string): string | null {
  const trimmed = text.trim();
  if (DRAFT_ID.test(trimmed)) return trimmed;
  return draftIdFromUrl(trimmed) ?? draftIdFromUrl(`https://${trimmed}`);
}

/** What the Sleeper page tap posts to the content script when the page's own socket
 * has just told it about a pick in the draft it shows. It carries nothing else. */
export const SLEEPER_PICK_SEEN = "ontheclock-sleeper-pick-seen";

/** The most of one socket message that is looked at. Pick messages are small; a
 * large one (a whole player list) is not read through for a hint. */
export const MAX_HINT_SCAN_CHARS = 64_000;

/**
 * Does this message from the Sleeper page's socket look like news of a pick in
 * `draftId`? Only a hint: it names the draft and says "pick". Sleeper's socket
 * messages are not documented, so this is deliberately loose; the server still reads
 * the picks from Sleeper's API, and a wrong guess costs one extra read.
 */
export function mentionsPick(data: unknown, draftId: string): boolean {
  const text = socketText(data);
  if (text === null || draftId === "") return false;
  return text.includes(draftId) && /pick/i.test(text);
}

/** What the tap posts when the page's socket says the draft itself changed (a pause, a
 * trade, the order): the draft's id and nothing else. */
export const SLEEPER_DRAFT_CHANGED = "ontheclock-sleeper-draft-changed";

/**
 * Is this a new copy of `draftId` from the page's socket, other than for a pick? The
 * frames are Phoenix's `[join_ref, ref, topic, event, payload]`, the event
 * `draft_updated...` (see `auction-block.ts`). Which changes Sleeper sends one for isn't
 * known, so this only brings a read forward.
 */
export function draftChanged(data: unknown, draftId: string): boolean {
  const text = socketText(data);
  if (text === null || !text.includes('"draft_updated')) return false;
  let frame: unknown;
  try {
    frame = JSON.parse(text);
  } catch {
    return false;
  }
  if (!Array.isArray(frame) || frame.length !== 5) return false;
  const [, , topic, event] = frame as unknown[];
  if (topic !== `draft:${draftId}` || typeof event !== "string") return false;
  return event.startsWith("draft_updated") && event !== "draft_updated_by_pick";
}

/** A socket message as text: null for anything else, or past `MAX_HINT_SCAN_CHARS`. */
export function socketText(data: unknown): string | null {
  let text: string;
  if (typeof data === "string") {
    text = data;
  } else if (data instanceof ArrayBuffer) {
    if (data.byteLength > MAX_HINT_SCAN_CHARS) return null;
    text = new TextDecoder().decode(data);
  } else {
    return null;
  }
  return text.length > MAX_HINT_SCAN_CHARS ? null : text;
}

/** The draft a message from the page tap is about, if it is the tap's hint. */
export function readPickSeen(data: unknown): string | null {
  return tapHint(data, SLEEPER_PICK_SEEN);
}

/** The draft the tap says changed, if the message is that. */
export function readDraftChanged(data: unknown): string | null {
  return tapHint(data, SLEEPER_DRAFT_CHANGED);
}

function tapHint(data: unknown, kind: string): string | null {
  if (typeof data !== "object" || data === null) return null;
  const message = data as { kind?: unknown; draftId?: unknown };
  if (message.kind !== kind || typeof message.draftId !== "string") return null;
  return DRAFT_ID.test(message.draftId) ? message.draftId : null;
}
