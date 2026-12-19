/**
 * Talking to the board routes (`GET /api/v1/board`, `/api/v1/board/notes`). No browser
 * globals: the page passes its own `fetch`. Every call is bounded by a timeout and never
 * throws; an access key goes only to a server the dashboard would send it to.
 */
import type { BoardOut, NoteOut } from "../core/api.gen";
import { checkServerUrl } from "../core/server-url";
import type { TextStore } from "../dashboard/remembered";
import { NEEDS_HTTPS } from "../stats/load";
import { TAGS, type Tag } from "./model";

export type BoardFetch = (
  url: string,
  init: {
    method?: "GET" | "PUT" | "DELETE";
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

export const LOAD_TIMEOUT_MS = 30_000;
export const MAX_NOTE = 500;

export interface Format {
  readonly scoring: "ppr" | "half" | "std";
  readonly superflex: boolean;
  readonly teams: number;
  readonly passTd: 4 | 6;
}

export const DEFAULT_FORMAT: Format = { scoring: "ppr", superflex: false, teams: 12, passTd: 4 };
const FORMAT_KEY = "ontheclock.board.format.v1";

/** The format this browser used last; anything that is not a valid format is the default. */
export function loadFormat(storage: TextStore): Format {
  try {
    const raw: unknown = JSON.parse(storage.getItem(FORMAT_KEY) ?? "null");
    if (typeof raw !== "object" || raw === null) return DEFAULT_FORMAT;
    const v = raw as Record<string, unknown>;
    const scoring = v.scoring === "ppr" || v.scoring === "half" || v.scoring === "std";
    const teams =
      Number.isInteger(v.teams) && (v.teams as number) >= 4 && (v.teams as number) <= 20;
    if (
      !scoring ||
      !teams ||
      typeof v.superflex !== "boolean" ||
      (v.passTd !== 4 && v.passTd !== 6)
    )
      return DEFAULT_FORMAT;
    return {
      scoring: v.scoring as Format["scoring"],
      superflex: v.superflex,
      teams: v.teams as number,
      passTd: v.passTd,
    };
  } catch {
    return DEFAULT_FORMAT;
  }
}

export function saveFormat(storage: TextStore, format: Format): void {
  try {
    storage.setItem(FORMAT_KEY, JSON.stringify(format));
  } catch {
    // Storage full or blocked: the page works, it just forgets next time.
  }
}

export function boardPath(format: Format): string {
  const q = new URLSearchParams({
    scoring: format.scoring,
    superflex: String(format.superflex),
    teams: String(format.teams),
    pass_td: String(format.passTd),
  });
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
      return { kind: "problem", message: "Too many tries from here. Wait a minute." };
    case 503:
      return {
        kind: "problem",
        message: "The server can't read the projections right now. Try again in a minute.",
      };
    default:
      return { kind: "problem", message: `The server answered ${status}. Try again soon.` };
  }
}

const UNEXPECTED = "The server's answer wasn't what this page expects.";

async function call<T>(
  fetchFn: BoardFetch,
  baseUrl: string,
  token: string,
  path: string,
  init: { method?: "GET" | "PUT" | "DELETE"; body?: unknown },
  read: (body: unknown) => T | undefined,
  timeoutMs: number,
): Promise<Result<T>> {
  const secure = checkServerUrl(baseUrl).ok;
  const headers: Record<string, string> = { Accept: "application/json" };
  if (token !== "" && secure) headers.Authorization = `Bearer ${token}`;
  if (init.body !== undefined) headers["Content-Type"] = "application/json";
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const answer = await fetchFn(`${baseUrl}${path}`, {
      method: init.method ?? "GET",
      headers,
      ...(init.body === undefined ? {} : { body: JSON.stringify(init.body) }),
      signal: controller.signal,
      credentials: "same-origin",
    });
    if (answer.status === 401 && !secure) return { kind: "problem", message: NEEDS_HTTPS };
    if (answer.status !== 200) return failure(answer.status, secure ? token : "");
    const value = read(await answer.json());
    return value === undefined ? { kind: "problem", message: UNEXPECTED } : { kind: "ok", value };
  } catch {
    return { kind: "problem", message: "Couldn't reach the server. Try again in a moment." };
  } finally {
    clearTimeout(timer);
  }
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
