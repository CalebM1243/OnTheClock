/**
 * Answers asked for before the page's own code is here. A small script at the top of the page
 * (site/early-start.ts) calls `askEarly` for what the page will need first; when the page then
 * asks for the same address with the same key, `fetchEarly` hands it that answer instead of
 * asking again. On a slow phone the answer is then on its way while the code still loads.
 *
 * Kept in memory only, for one use and a short while. Never throws or hides a failure: an
 * early request that got lost is simply asked again, and anything not asked early goes to
 * `fetch` untouched.
 */
import { keyHeaders } from "./ask";

/** An early answer older than this is not used: it is asked for again. */
export const EARLY_MS = 15_000;
/** A league's kind is asked for by several parts of the page at once: they share one answer. */
const SHARED = /\/format$/;
const SHARED_MS = 5_000;

interface Early {
  readonly key: string;
  readonly at: number;
  readonly answer: Promise<Response>;
  readonly stop: AbortController;
}

const waiting = new Map<string, Early>();

const keyOf = (init: RequestInit | undefined): string =>
  (init?.headers as Record<string, string> | undefined)?.Authorization ?? "";

function send(url: string, init: RequestInit): Early {
  const stop = new AbortController();
  const answer = fetch(url, { ...init, signal: stop.signal });
  answer.catch(() => undefined); // read, and asked again, by whoever wants it
  return { key: keyOf(init), at: performance.now(), answer, stop };
}

/** Ask for `path` now. `token` goes along only to an address the key may be sent to. */
export function askEarly(origin: string, token: string, path: string): void {
  const url = `${origin}${path}`;
  if (waiting.has(url)) return;
  const init: RequestInit = {
    headers: { Accept: "application/json", ...keyHeaders(origin, token) },
    credentials: "same-origin",
  };
  if (path === "/auth/me") init.cache = "no-store";
  waiting.set(url, send(url, init));
}

/** Rejects when the asker gives up (its own time limit), however the answer was asked for. */
function orAborted(answer: Promise<Response>, init: RequestInit | undefined): Promise<Response> {
  const signal = init?.signal;
  if (signal === null || signal === undefined) return answer;
  return new Promise((resolve, reject) => {
    const gone = (): void => reject(signal.reason as Error);
    if (signal.aborted) return void gone();
    signal.addEventListener("abort", gone, { once: true });
    answer.then(resolve, reject);
  });
}

/** The early answer under `name`, if it was asked with the same key and isn't too old; one
 * that can't be used is dropped. */
function usable(name: string, key: string, limit: number): Early | undefined {
  const early = waiting.get(name);
  if (early === undefined) return undefined;
  if (early.key === key && performance.now() - early.at <= limit) return early;
  waiting.delete(name);
  return undefined;
}

/** `fetch`, for a page's own calls: the early answer when there is one, else the network. */
export function fetchEarly(url: string, init?: RequestInit): Promise<Response> {
  if (init?.method !== undefined && init.method !== "GET") return fetch(url, init);
  const shared = SHARED.test(url);
  // Some callers name only the path: the early answers are kept under the whole address.
  const name = url.startsWith("/") && typeof location !== "undefined" ? location.origin + url : url;
  let early = usable(name, keyOf(init), shared ? SHARED_MS : EARLY_MS);
  if (early === undefined) {
    if (!shared) return fetch(url, init);
    early = send(url, init ?? {});
    waiting.set(name, early);
  }
  if (!shared) {
    waiting.delete(name);
    const { stop } = early;
    init?.signal?.addEventListener("abort", () => stop.abort(), { once: true });
  }
  const mine = early;
  const answer = mine.answer.then(
    (found) => {
      if (!shared) return found;
      // Only a good answer is worth sharing: "Try again" must reach the server.
      if (!found.ok && waiting.get(name) === mine) waiting.delete(name);
      return found.clone();
    },
    () => {
      if (waiting.get(name) === mine) waiting.delete(name);
      return fetch(url, init);
    },
  );
  return orAborted(answer, init);
}

/** Forget every early answer (tests). */
export function forgetEarly(): void {
  waiting.clear();
}

/**
 * The address of the list the Prep board showed last on this device, so the next visit can
 * ask for it while the page's code is still on its way (site/early-start.ts). It names a
 * league's shape (scoring, teams, lineup), never a person or a league. Kept here, with the
 * early answers, so it adds no file to a page's first download. Blocked or full storage is
 * treated as empty.
 */
export const BOARD_ASKED_KEY = "ontheclock.board.asked.v1";

/** The board's own route, and nothing else: the early script sends the access key with it. */
const ROUTE = "/api/v1/board?";
const SAFE = /^[\w%=&.,+-]{1,600}$/;

interface AskedStore {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}

/** The list's address as last shown, or `null`: only ever the board's own route. */
export function lastBoardPath(store: AskedStore): string | null {
  try {
    const path = store.getItem(BOARD_ASKED_KEY) ?? "";
    return path.startsWith(ROUTE) && SAFE.test(path.slice(ROUTE.length)) ? path : null;
  } catch {
    return null;
  }
}

/** Called when a list has come in and is shown. */
export function rememberBoardPath(store: AskedStore, path: string): void {
  try {
    const safe = path.startsWith(ROUTE) && SAFE.test(path.slice(ROUTE.length));
    if (safe && store.getItem(BOARD_ASKED_KEY) !== path) store.setItem(BOARD_ASKED_KEY, path);
  } catch {
    // Blocked or full storage: the next visit asks when its code is in, as before.
  }
}
