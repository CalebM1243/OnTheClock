/**
 * The account page's calls: what the server keeps for this account
 * (`GET /api/v1/account`) and deleting it (`DELETE /api/v1/account`). No browser
 * globals here: the page passes its own `fetch`.
 */
import { isHostAnswer, SERVER_OFF } from "../core/host-answer";
import type { AccountDataOut, DeletedOut, ImportedLeagueOut, KeptOut } from "../core/api.gen";
import { checkServerUrl } from "../core/server-url";
import { NEEDS_HTTPS } from "../stats/load";

export const ACCOUNT_PATH = "/api/v1/account";
export const IMPORTS_PATH = "/api/v1/imports";
export const ALERTS_PATH = "/api/v1/alerts";
export const LOAD_TIMEOUT_MS = 15_000;

export type AccountFetch = (
  url: string,
  init: {
    method?: "GET" | "DELETE";
    headers: Record<string, string>;
    body?: string;
    signal?: AbortSignal;
    credentials: "same-origin";
  },
) => Promise<{ status: number; json(): Promise<unknown> }>;

type Failure =
  /** The server wants a key or a sign-in (none was sent, or it was wrong). */
  | { readonly kind: "needs-key"; readonly wrongKey: boolean }
  /** Let in, but with the operator's shared key: there is no account. */
  | { readonly kind: "no-account" }
  | { readonly kind: "problem"; readonly message: string };

export type LoadedAccount = { readonly kind: "ok"; readonly data: AccountDataOut } | Failure;
export type DeleteResult = { readonly kind: "deleted"; readonly result: DeletedOut } | Failure;

const UNREACHABLE = "Couldn't reach the server. Try again in a moment.";

async function call<R>(
  fetchFn: AccountFetch,
  baseUrl: string,
  token: string,
  init: { method: "GET" | "DELETE"; body?: string },
  read: (status: number, body: unknown, sentKey: boolean) => R | Failure,
  timeoutMs: number,
  path: string = ACCOUNT_PATH,
): Promise<R | Failure> {
  // The key goes only to a server the dashboard would send it to; a signed-in
  // browser's cookie goes along on its own (same origin only).
  const secure = checkServerUrl(baseUrl).ok;
  const headers: Record<string, string> = { Accept: "application/json" };
  if (token !== "" && secure) headers.Authorization = `Bearer ${token}`;
  if (init.body !== undefined) headers["Content-Type"] = "application/json";
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const answer = await fetchFn(`${baseUrl}${path}`, {
      ...init,
      headers,
      signal: controller.signal,
      credentials: "same-origin",
    });
    let body: unknown = null;
    try {
      body = await answer.json();
    } catch {
      body = null;
    }
    // The host's own answer (server switched off) is not "already gone" or any refusal.
    if (isHostAnswer(answer.status, body ?? undefined))
      return { kind: "problem", message: SERVER_OFF };
    const result = read(answer.status, body, headers.Authorization !== undefined);
    if (isFailure(result) && result.kind === "needs-key" && !secure)
      return { kind: "problem", message: NEEDS_HTTPS };
    return result;
  } catch {
    return { kind: "problem", message: UNREACHABLE };
  } finally {
    clearTimeout(timer);
  }
}

function isFailure(value: unknown): value is Failure {
  const kind = (value as { kind?: unknown }).kind;
  return kind === "needs-key" || kind === "no-account" || kind === "problem";
}

/** The server's own words for a refusal, when it sent some; else `fallback`. */
function detail(body: unknown, fallback: string): string {
  const text = (body as { detail?: unknown } | null)?.detail;
  return typeof text === "string" && text.length > 0 && text.length <= 300 ? text : fallback;
}

function failure(status: number, body: unknown, sentKey: boolean): Failure {
  if (status === 401) return { kind: "needs-key", wrongKey: sentKey };
  if (status === 409) return { kind: "no-account" };
  if (status === 429) return { kind: "problem", message: "Too many requests. Wait a minute." };
  if (status === 403)
    return { kind: "problem", message: "The server refused this request. Reload the page." };
  return { kind: "problem", message: detail(body, `The server answered ${status}.`) };
}

export function looksLikeAccountData(body: unknown): body is AccountDataOut {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return (
    typeof value.name === "string" &&
    (value.signIn === "google" || value.signIn === "key") &&
    (value.email === null || typeof value.email === "string") &&
    typeof value.createdAt === "string" &&
    Array.isArray(value.sessions) &&
    Array.isArray(value.kept) &&
    value.kept.every(
      (k) =>
        typeof k === "object" &&
        k !== null &&
        typeof (k as { what?: unknown }).what === "string" &&
        typeof (k as { count?: unknown }).count === "number",
    )
  );
}

function looksLikeDeleted(body: unknown): body is DeletedOut {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return (
    typeof value.sessionsEnded === "number" &&
    typeof value.inviteRemoved === "boolean" &&
    Array.isArray(value.removed)
  );
}

/** What the server keeps for this account. Never throws. */
export function loadAccount(
  fetchFn: AccountFetch,
  baseUrl: string,
  token: string,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<LoadedAccount> {
  return call<LoadedAccount>(
    fetchFn,
    baseUrl,
    token,
    { method: "GET" },
    (status, body, sentKey) => {
      if (status !== 200) return failure(status, body, sentKey);
      return looksLikeAccountData(body)
        ? { kind: "ok", data: body }
        : { kind: "problem", message: "The server's answer didn't make sense." };
    },
    timeoutMs,
  );
}

/** Delete this account and everything kept for it. `confirm` is the account's name,
 * typed by the person. Never throws. */
export function deleteAccount(
  fetchFn: AccountFetch,
  baseUrl: string,
  token: string,
  confirm: string,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<DeleteResult> {
  return call<DeleteResult>(
    fetchFn,
    baseUrl,
    token,
    { method: "DELETE", body: JSON.stringify({ confirm }) },
    (status, body, sentKey) => {
      if (status !== 200) return failure(status, body, sentKey);
      return looksLikeDeleted(body)
        ? { kind: "deleted", result: body }
        : { kind: "problem", message: "The server's answer didn't make sense." };
    },
    timeoutMs,
  );
}

/** Whether what the person typed names the account (as the server checks it). */
export function confirms(typed: string, name: string): boolean {
  return typed.trim().toLowerCase() === name.toLowerCase();
}

/** `2026-12-15T09:00:00Z` -> `Dec 15, 2026`, the same on every machine. */
export function dayText(iso: string): string {
  const day = new Date(iso);
  if (Number.isNaN(day.getTime())) return "unknown";
  const months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ");
  return `${months[day.getUTCMonth()]} ${day.getUTCDate()}, ${day.getUTCFullYear()}`;
}

export type LoadedImports =
  { readonly kind: "ok"; readonly leagues: readonly ImportedLeagueOut[] } | Failure;
export type ImportDeleted = { readonly kind: "deleted" } | Failure;

function looksLikeImport(body: unknown): body is ImportedLeagueOut {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return (
    typeof value.league === "string" &&
    /^[0-9a-f]{16}$/.test(value.league) &&
    typeof value.platform === "string" &&
    typeof value.addedAt === "string" &&
    Array.isArray(value.seasons) &&
    value.seasons.every((s) => typeof s === "string")
  );
}

/** The leagues whose past drafts this account shared. Never throws. */
export function loadImports(
  fetchFn: AccountFetch,
  baseUrl: string,
  token: string,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<LoadedImports> {
  return call<LoadedImports>(
    fetchFn,
    baseUrl,
    token,
    { method: "GET" },
    (status, body, sentKey) => {
      if (status !== 200) return failure(status, body, sentKey);
      return Array.isArray(body) && body.every(looksLikeImport)
        ? { kind: "ok", leagues: body }
        : { kind: "problem", message: "The server's answer didn't make sense." };
    },
    timeoutMs,
    IMPORTS_PATH,
  );
}

/** Delete one shared league. `league` is the server's code for it. Never throws. */
export function deleteImport(
  fetchFn: AccountFetch,
  baseUrl: string,
  token: string,
  league: string,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<ImportDeleted> {
  return call<ImportDeleted>(
    fetchFn,
    baseUrl,
    token,
    { method: "DELETE" },
    (status, body, sentKey) =>
      // 404: already gone, which is what was asked for.
      status === 204 || status === 404 ? { kind: "deleted" } : failure(status, body, sentKey),
    timeoutMs,
    `${IMPORTS_PATH}/${league}`,
  );
}

export type LoadedAlerts =
  { readonly kind: "ok"; readonly available: boolean; readonly devices: number } | Failure;

/** Whether phone alerts can be had here and on how many phones they are set up for this
 * account (the Lineup tab sets them). Never throws. */
export function loadAlerts(
  fetchFn: AccountFetch,
  baseUrl: string,
  token: string,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<LoadedAlerts> {
  return call<LoadedAlerts>(
    fetchFn,
    baseUrl,
    token,
    { method: "GET" },
    (status, body, sentKey) => {
      if (status !== 200) return failure(status, body, sentKey);
      const value = body as { available?: unknown; devices?: unknown } | null;
      return typeof value?.available === "boolean" &&
        typeof value.devices === "number" &&
        Number.isInteger(value.devices) &&
        value.devices >= 0
        ? { kind: "ok", available: value.available, devices: value.devices }
        : { kind: "problem", message: "The server's answer didn't make sense." };
    },
    timeoutMs,
    ALERTS_PATH,
  );
}

export interface KeptSplit {
  /** The places that hold something (or whose count failed, which is never hidden). */
  readonly shown: readonly KeptOut[];
  /** The places that hold nothing. */
  readonly empty: readonly KeptOut[];
}

/** Split what is kept into what holds something and what holds nothing. A count that
 * failed (-1) is "shown": the person may not be told "nothing" when we don't know. */
export function splitKept(kept: readonly KeptOut[]): KeptSplit {
  return {
    shown: kept.filter((k) => k.count !== 0),
    empty: kept.filter((k) => k.count === 0),
  };
}
