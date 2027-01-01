/**
 * The two tiny things a page tells the server by itself: that it broke (#1345), and that a
 * share card was shared, copied or saved (#1182). Both are fire and forget.
 *
 * A broken page's report holds only a page name from the fixed list, the error's type, up
 * to two of our own script names with line and column, the device kind and, from the
 * extension, its version. Never the message, the address, or anything a person typed:
 * error messages can hold them.
 *
 * Where they go depends on where the code runs (a page of the site posts them itself, the
 * panel on a draft page hands them to its background worker), so each sets an `Outbox`.
 * With none set, nothing is sent.
 */

export const ERROR_TYPES = [
  "Error",
  "TypeError",
  "RangeError",
  "ReferenceError",
  "SyntaxError",
  "URIError",
  "EvalError",
  "AggregateError",
  "DOMException",
  "other",
] as const;

export const SHARE_CARDS = [
  "draft-grade",
  "practice-grade",
  "week-win",
  "week-loss",
  "rivalry",
  "playoff-chance",
  "title-chance",
  "champion",
  "season",
  "picks",
] as const;
export const SHARE_HOWS = ["share", "copy", "save"] as const;

export type ShareCard = (typeof SHARE_CARDS)[number];
export type ShareHow = (typeof SHARE_HOWS)[number];

export interface PageError {
  readonly page: string;
  readonly type: (typeof ERROR_TYPES)[number];
  /** "league-Ab12.js:3:4567", at most two, only our own files. */
  readonly places: readonly string[];
  readonly device: "phone" | "computer";
}

export interface Outbox {
  /** Where our own scripts are served from, ending in "/". */
  readonly base: string;
  /** The page's name when the guard that caught the error has none of its own. */
  readonly page: () => string;
  readonly pageError: (report: PageError) => void;
  readonly shared: (card: ShareCard, how: ShareHow) => void;
}

let outbox: Outbox | null = null;
let reported = false;

/** What the panel sent its worker, checked: a content script runs in a page we do not
 * control. Null unless every field is from our lists or has our shape. */
export function readPageError(value: unknown): PageError | null {
  if (typeof value !== "object" || value === null) return null;
  const { page, type, places, device } = value as Record<string, unknown>;
  if (page !== "panel-espn" && page !== "panel-sleeper") return null;
  const known = ERROR_TYPES.find((name) => name === type);
  if (known === undefined || (device !== "phone" && device !== "computer")) return null;
  if (!Array.isArray(places) || places.length > 2) return null;
  const whole = new RegExp(`^${PLACE.source}$`);
  if (!places.every((place) => typeof place === "string" && whole.test(place))) return null;
  return { page, type: known, places: places as string[], device };
}

export function setOutbox(next: Outbox | null): void {
  outbox = next;
}

/** A new page view (tests): the next break is reported again. */
export function forgetReported(): void {
  reported = false;
}

const PLACE = /([A-Za-z0-9._-]{1,80}\.js)(?:\?[^\s:)]*)?:(\d{1,7}):(\d{1,7})/;

/** The first two places in our own scripts that the stack names. */
export function ownPlaces(stack: unknown, base: string): string[] {
  if (typeof stack !== "string") return [];
  const places: string[] = [];
  for (const line of stack.split("\n")) {
    const at = line.indexOf(base);
    if (at < 0) continue;
    const found = PLACE.exec(line.slice(at + base.length));
    if (found === null) continue;
    places.push(`${found[1]}:${found[2]}:${found[3]}`);
    if (places.length === 2) break;
  }
  return places;
}

function errorType(error: unknown): PageError["type"] {
  const name = (error as { name?: unknown } | null)?.name;
  if (error instanceof DOMException) return "DOMException";
  return ERROR_TYPES.find((type) => type === name) ?? "other";
}

function device(): PageError["device"] {
  const agent = typeof navigator === "undefined" ? "" : navigator.userAgent;
  return /Mobi|Android|iPhone|iPad|iPod/.test(agent) ? "phone" : "computer";
}

/**
 * One report a page view. `page`: the name of the part that broke, when the caller knows
 * it. `stray`: the error came from a listener, not from one of our boundaries, so it
 * counts only when its stack names our own scripts (a browser extension's errors reach
 * the page too).
 */
export function reportCrash(error: unknown, page?: string, stray = false): void {
  if (outbox === null || reported) return;
  try {
    const places = ownPlaces((error as { stack?: unknown } | null)?.stack, outbox.base);
    if (stray && places.length === 0) return;
    reported = true;
    outbox.pageError({
      page: page ?? outbox.page(),
      type: errorType(error),
      places,
      device: device(),
    });
  } catch {
    // Telling the owner must never break anything itself.
  }
}

export function noteShared(card: ShareCard, how: ShareHow): void {
  try {
    outbox?.shared(card, how);
  } catch {
    // The same: the picture is already shared.
  }
}

/** Errors no boundary sees: thrown in a tap's handler or a timer, or a promise nobody
 * caught. The page is left as it is. Returns a function that stops listening. */
export function watchStrays(target: Window): () => void {
  const onError = (event: ErrorEvent): void => reportCrash(event.error, undefined, true);
  const onRejection = (event: PromiseRejectionEvent): void => {
    // A request given up on is not a fault, nor a fade the next page doesn't take part in.
    const why = event.reason as { name?: unknown; message?: unknown } | null;
    if (why?.name === "AbortError" || String(why?.message).startsWith("Transition was")) return;
    reportCrash(event.reason, undefined, true);
  };
  target.addEventListener("error", onError);
  target.addEventListener("unhandledrejection", onRejection);
  return () => {
    target.removeEventListener("error", onError);
    target.removeEventListener("unhandledrejection", onRejection);
  };
}
