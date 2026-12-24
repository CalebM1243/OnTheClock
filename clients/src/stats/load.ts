/**
 * Fetching the stats page's data (`GET /api/v1/stats`) and what each answer means for
 * the page. No browser globals here: the page passes its own `fetch`.
 */
import { hostAnswered, SERVER_OFF } from "../core/host-answer";
import type { Scoreboard } from "../core/api.gen";
import { checkServerUrl } from "../core/server-url";

export type StatsFetch = (
  url: string,
  init: { headers: Record<string, string>; signal?: AbortSignal },
) => Promise<{ status: number; json(): Promise<unknown> }>;

export type Loaded<T = Scoreboard> =
  | { readonly kind: "ok"; readonly board: T }
  /** The server wants a key (none was sent, or it was wrong). */
  | { readonly kind: "needs-key"; readonly wrongKey: boolean }
  | { readonly kind: "problem"; readonly message: string };

export const STATS_PATH = "/api/v1/stats";
export const LOAD_TIMEOUT_MS = 10_000;

export const NEEDS_HTTPS =
  "This page only sends your access key over https. Open it at its https:// address.";

/** Ask the server for the stats, with the key if there is one. The key goes only to
 * a server the dashboard would send it to (https, or http on this computer); over
 * plain http the page asks without it, which still works when the stats are public.
 * Never throws, and gives up after `timeoutMs` so the page never waits forever. */
export async function loadStats(
  fetchFn: StatsFetch,
  baseUrl: string,
  token: string,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<Loaded> {
  return loadShowcase(fetchFn, baseUrl, token, STATS_PATH, looksLikeScoreboard, timeoutMs);
}

/** The same for any of the showcase pages' data: `path` on the server, accepted when
 * `looksRight` says the body has the shape the page draws. */
export async function loadShowcase<T>(
  fetchFn: StatsFetch,
  baseUrl: string,
  token: string,
  path: string,
  looksRight: (body: unknown) => body is T,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<Loaded<T>> {
  const secure = checkServerUrl(baseUrl).ok;
  const headers: Record<string, string> = { Accept: "application/json" };
  if (token !== "" && secure) headers.Authorization = `Bearer ${token}`;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const answer = await fetchFn(baseUrl + path, { headers, signal: controller.signal });
    if (await hostAnswered(answer)) return { kind: "problem", message: SERVER_OFF };
    const loaded = await readAnswer(answer, secure ? token : "", looksRight);
    return loaded.kind === "needs-key" && !secure
      ? { kind: "problem", message: NEEDS_HTTPS }
      : loaded;
  } catch {
    return { kind: "problem", message: "Couldn't reach the server. Try again in a moment." };
  } finally {
    clearTimeout(timer);
  }
}

async function readAnswer<T>(
  answer: { status: number; json(): Promise<unknown> },
  token: string,
  looksRight: (body: unknown) => body is T,
): Promise<Loaded<T>> {
  switch (answer.status) {
    case 200: {
      const body = await answer.json();
      return looksRight(body)
        ? { kind: "ok", board: body }
        : { kind: "problem", message: "The server's answer wasn't what this page expects." };
    }
    case 401:
      return { kind: "needs-key", wrongKey: token !== "" };
    case 429:
      return { kind: "problem", message: "Too many tries from here. Wait a minute." };
    case 503:
      return { kind: "problem", message: "The server isn't open yet." };
    default:
      return { kind: "problem", message: `The server answered ${answer.status}.` };
  }
}

/** Enough of a check that the page can draw without tripping: the server is ours and
 * its shape is pinned by the contract test, but a proxy's error page is not. */
export function looksLikeScoreboard(body: unknown): body is Scoreboard {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return ["edge", "prediction", "speed"].every((section) => {
    const part = value[section];
    return (
      typeof part === "object" &&
      part !== null &&
      Array.isArray((part as { rows?: unknown }).rows) &&
      (part as { rows: unknown[] }).rows.length > 0
    );
  });
}
