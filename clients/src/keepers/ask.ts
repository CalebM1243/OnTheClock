/**
 * The part of the keeper calculator's talk with the server that other pages use too: the
 * request itself, reading a Sleeper league and finding players. A file of its own, so a
 * page that only reads a league doesn't download the keeper page's code (`load.ts`, which
 * passes these on).
 */
import { readableDetail } from "../site/problem-words";
import { ask, noAnswerProblem, unanswered } from "../core/ask";
import { BAD_ANSWER, NEEDS_HTTPS, errorText } from "../core/words";
import type { FoundPlayer, LeagueReadOut } from "../core/api.gen";

export type KeepersFetch = (
  url: string,
  init: {
    method?: string;
    headers: Record<string, string>;
    body?: string;
    signal?: AbortSignal;
    credentials?: "same-origin";
  },
) => Promise<{ status: number; json(): Promise<unknown> }>;

export type Failure =
  | { readonly kind: "needs-key"; readonly wrongKey: boolean }
  /** `connect`: Yahoo wants connecting (again), on the Account page. */
  | { readonly kind: "problem"; readonly message: string; readonly connect?: boolean };
export type Loaded<T> = { readonly kind: "ok"; readonly value: T } | Failure;

export const LOAD_TIMEOUT_MS = 40_000;
const UNEXPECTED = BAD_ANSWER;

function failure(status: number, sent: string, detail: string | null): Failure {
  switch (status) {
    case 401:
      return { kind: "needs-key", wrongKey: sent !== "" };
    case 404:
    case 409:
    case 422:
    case 502:
    case 503:
      return { kind: "problem", message: readableDetail(status, detail) ?? errorText(status) };
    case 424:
      return {
        kind: "problem",
        message: readableDetail(status, detail) ?? "Connect your Yahoo account again.",
        connect: true,
      };
    case 429:
      return { kind: "problem", message: "Too many tries from here. Wait a minute." };
    default:
      return { kind: "problem", message: errorText(status) };
  }
}

async function detailOf(answer: { json(): Promise<unknown> }): Promise<string | null> {
  try {
    const body = (await answer.json()) as { detail?: unknown };
    return typeof body.detail === "string" ? body.detail.slice(0, 300) : null;
  } catch {
    return null;
  }
}

export async function call<T>(
  fetchFn: KeepersFetch,
  baseUrl: string,
  token: string,
  path: string,
  body: unknown,
  looks: (value: unknown) => value is T,
): Promise<Loaded<T>> {
  const got = await ask(
    fetchFn,
    baseUrl,
    token,
    path,
    body === undefined ? {} : { method: "POST", body: JSON.stringify(body) },
    LOAD_TIMEOUT_MS,
    async (answer, { secure, sent }): Promise<Loaded<T>> => {
      if (answer.status !== 200) {
        const failed = failure(answer.status, sent, await detailOf(answer));
        return failed.kind === "needs-key" && !secure
          ? { kind: "problem", message: NEEDS_HTTPS }
          : failed;
      }
      const value = await answer.json();
      return looks(value) ? { kind: "ok", value } : { kind: "problem", message: UNEXPECTED };
    },
  );
  return unanswered(got) ? noAnswerProblem(got) : got;
}

export function findPlayers(
  fetchFn: KeepersFetch,
  baseUrl: string,
  token: string,
  query: string,
): Promise<Loaded<readonly FoundPlayer[]>> {
  const path = `/api/v1/keepers/players?q=${encodeURIComponent(query.trim())}`;
  return call(fetchFn, baseUrl, token, path, undefined, looksLikePlayers);
}

/** A Sleeper league id from what was typed: the id itself or a link with it. */
export function leagueIdFrom(text: string): string | null {
  const found = /(?:^|\/leagues?\/)(\d{6,24})(?:\/|$|\?)/.exec(text.trim());
  if (found !== null) return found[1] ?? null;
  return /^\d{6,24}$/.test(text.trim()) ? text.trim() : null;
}

/** Your Sleeper keeper league's format, players and their costs (last season's round,
 * less `roundsEarlier`; last season's price in an auction). */
export function readLeague(
  fetchFn: KeepersFetch,
  baseUrl: string,
  token: string,
  leagueId: string,
  user: string,
  roundsEarlier: number,
): Promise<Loaded<LeagueReadOut>> {
  const query = new URLSearchParams({ user: user.trim(), roundsEarlier: String(roundsEarlier) });
  const path = `/api/v1/keepers/sleeper/${encodeURIComponent(leagueId)}?${query.toString()}`;
  return call(fetchFn, baseUrl, token, path, undefined, looksLikeRead);
}

export function looksLikeRead(body: unknown): body is LeagueReadOut {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return typeof value.league === "object" && value.league !== null && Array.isArray(value.players);
}

export function looksLikePlayers(body: unknown): body is readonly FoundPlayer[] {
  return (
    Array.isArray(body) &&
    body.every(
      (p: unknown) =>
        typeof p === "object" &&
        p !== null &&
        typeof (p as { playerId?: unknown }).playerId === "string",
    )
  );
}
