/**
 * The account page's calls: what the server keeps for this account
 * (`GET /api/v1/account`) and deleting it (`DELETE /api/v1/account`). No browser
 * globals here: the page passes its own `fetch`.
 */
import type { AccountDataOut, DeletedOut } from "../core/api.gen";
import { checkServerUrl } from "../core/server-url";
import { NEEDS_HTTPS } from "../stats/load";

export const ACCOUNT_PATH = "/api/v1/account";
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
    const answer = await fetchFn(`${baseUrl}${ACCOUNT_PATH}`, {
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
