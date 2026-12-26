/**
 * Talking to the board routes (`GET /api/v1/board`, `/api/v1/board/notes`). No browser
 * globals: the page passes its own `fetch`. Every call is bounded by a timeout and never
 * throws; an access key goes only to a server the dashboard would send it to.
 */
import { keepingOf, type Keeping } from "../league/keeping";
import { kindIn, type Kind } from "../site/league-kind";
import type { Slots } from "../cheatsheet/settings";
import { ask, noAnswerProblem, unanswered } from "../core/ask";
import { BAD_ANSWER, NEEDS_HTTPS, TOO_MANY, errorText } from "../core/words";
import type { BoardOut, NoteOut } from "../core/api.gen";
import { TAGS, type Tag } from "./model";

export type BoardFetch = (
  url: string,
  init: {
    method?: "GET" | "POST" | "PUT" | "DELETE";
    headers: Record<string, string>;
    body?: string;
    signal?: AbortSignal;
    credentials?: "same-origin";
  },
) => Promise<{ status: number; json(): Promise<unknown> }>;

export type Result<T> =
  | { readonly kind: "ok"; readonly value: T }
  | { readonly kind: "needs-key"; readonly wrongKey: boolean }
  | { readonly kind: "problem"; readonly message: string };

/** The answer to a 429; loading a notes file waits and goes on when it sees it. */
export { TOO_MANY };
export const LOAD_TIMEOUT_MS = 30_000;
export const MAX_NOTE = 500;

export interface Format {
  readonly scoring: "ppr" | "half" | "std";
  readonly superflex: boolean;
  readonly teams: number;
  readonly passTd: 4 | 6;
  /** Extra points per tight end catch, when the league pays any. */
  readonly tePremium?: number;
  /** The league's lineup and bench, when its starters are not the usual ones. */
  readonly slots?: Slots;
  /** Only this season's rookies, for a league before its rookie draft. */
  readonly pool?: "rookies";
}

export function boardPath(format: Format): string {
  const q = new URLSearchParams({
    scoring: format.scoring,
    superflex: String(format.superflex),
    teams: String(format.teams),
    pass_td: String(format.passTd),
  });
  if (format.tePremium !== undefined) q.set("te_premium", String(format.tePremium));
  if (format.slots !== undefined) {
    const spots = Object.entries(format.slots).flatMap(([slot, n]) => Array<string>(n).fill(slot));
    q.set("slots", spots.join(","));
  }
  if (format.pool !== undefined) q.set("pool", format.pool);
  return `/api/v1/board?${q.toString()}`;
}

export function notePath(playerId: string): string {
  return `/api/v1/board/notes/${encodeURIComponent(playerId)}`;
}

function failure(status: number, token: string): Result<never> {
  switch (status) {
    case 401:
      return { kind: "needs-key", wrongKey: token !== "" };
    case 409:
      return { kind: "problem", message: "There are no projections for this season yet." };
    case 429:
      return { kind: "problem", message: TOO_MANY };
    case 503:
      return {
        kind: "problem",
        message: "We can't read the projections right now. Try again in a minute.",
      };
    default:
      return { kind: "problem", message: errorText(status) };
  }
}

const UNEXPECTED = BAD_ANSWER;

async function call<T>(
  fetchFn: BoardFetch,
  baseUrl: string,
  token: string,
  path: string,
  init: { method?: "GET" | "PUT" | "DELETE"; body?: unknown },
  read: (body: unknown) => T | undefined,
  timeoutMs: number,
): Promise<Result<T>> {
  const got = await ask(
    fetchFn,
    baseUrl,
    token,
    path,
    {
      method: init.method ?? "GET",
      ...(init.body === undefined ? {} : { body: JSON.stringify(init.body) }),
    },
    timeoutMs,
    async (answer, { secure, sent }): Promise<Result<T>> => {
      if (answer.status === 401 && !secure) return { kind: "problem", message: NEEDS_HTTPS };
      if (answer.status !== 200) return failure(answer.status, sent);
      const value = read(await answer.json());
      return value === undefined ? { kind: "problem", message: UNEXPECTED } : { kind: "ok", value };
    },
  );
  return unanswered(got) ? noAnswerProblem(got) : got;
}

export function looksLikeBoard(body: unknown): body is BoardOut {
  if (typeof body !== "object" || body === null) return false;
  const v = body as Record<string, unknown>;
  return (
    Array.isArray(v.players) && typeof v.historyDays === "number" && typeof v.teams === "number"
  );
}

export function looksLikeNote(value: unknown): value is NoteOut {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.playerId === "string" &&
    typeof v.note === "string" &&
    (v.tag === null || (TAGS as readonly unknown[]).includes(v.tag))
  );
}

export function loadBoard(
  fetchFn: BoardFetch,
  baseUrl: string,
  token: string,
  format: Format,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<Result<BoardOut>> {
  return call(
    fetchFn,
    baseUrl,
    token,
    boardPath(format),
    {},
    (b) => (looksLikeBoard(b) ? b : undefined),
    timeoutMs,
  );
}

/** What a Sleeper league says of the players its teams keep. */
export interface LeagueKeeps {
  readonly kind: Kind | null;
  /** Who is kept, before a keeper league's draft; `null` for any other league. */
  readonly keeping: Keeping | null;
}

const keepsOf = (body: unknown): LeagueKeeps => ({
  kind: kindIn(body),
  keeping: keepingOf(body),
});

export function loadKeeping(
  fetchFn: BoardFetch,
  baseUrl: string,
  token: string,
  leagueId: string,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<Result<LeagueKeeps>> {
  return call(
    fetchFn,
    baseUrl,
    token,
    `/api/v1/sleeper/leagues/${encodeURIComponent(leagueId)}/format`,
    {},
    keepsOf,
    timeoutMs,
  );
}

export function loadNotes(
  fetchFn: BoardFetch,
  baseUrl: string,
  token: string,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<Result<NoteOut[]>> {
  return call(
    fetchFn,
    baseUrl,
    token,
    "/api/v1/board/notes",
    {},
    (b) => (Array.isArray(b) && b.every(looksLikeNote) ? b : undefined),
    timeoutMs,
  );
}

/** Save the tag and note on a player; both empty removes it. `value` is the saved note,
 * or `null` when it was removed. */
export function saveNote(
  fetchFn: BoardFetch,
  baseUrl: string,
  token: string,
  playerId: string,
  tag: Tag | null,
  note: string,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<Result<NoteOut | null>> {
  return call(
    fetchFn,
    baseUrl,
    token,
    notePath(playerId),
    { method: "PUT", body: { tag, note } },
    (b) => (b === null ? null : looksLikeNote(b) ? b : undefined),
    timeoutMs,
  );
}
