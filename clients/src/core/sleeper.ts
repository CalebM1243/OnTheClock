/** Finding a Sleeper draft's id in what a page or a person gives us. */
import { DRAFT_ID } from "./channel";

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
  if (typeof data !== "object" || data === null) return null;
  const message = data as { kind?: unknown; draftId?: unknown };
  if (message.kind !== SLEEPER_PICK_SEEN || typeof message.draftId !== "string") return null;
  return DRAFT_ID.test(message.draftId) ? message.draftId : null;
}
