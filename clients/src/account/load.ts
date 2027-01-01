/**
 * The account page's calls: what the server keeps for this account
 * (`GET /api/v1/account`) and deleting it (`DELETE /api/v1/account`). No browser
 * globals here: the page passes its own `fetch`.
 */
import { readableDetail } from "../site/problem-words";
import type { KeptOut, SharedLink } from "../core/api.gen";
import { ask, noAnswerProblem, unanswered } from "../core/ask";
import { isHostAnswer, SERVER_OFF } from "../core/host-answer";
import { BAD_ANSWER, NEEDS_HTTPS, TOO_MANY, errorText } from "../core/words";
import type {
  AccountDataOut,
  DeletedOut,
  ImportedLeagueOut,
  LastSeasonOut,
  YahooAccountOut,
} from "../core/api.gen";

export const ACCOUNT_PATH = "/api/v1/account";
export const IMPORTS_PATH = "/api/v1/imports";
export const ALERTS_PATH = "/api/v1/alerts";
export const DATA_PATH = "/api/v1/account/data";
export const DATA_FILE = "handcuff-my-data.json";
export const LOAD_TIMEOUT_MS = 15_000;

export type AccountFetch = (
  url: string,
  init: {
    method?: "GET" | "DELETE" | "POST";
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

async function call<R>(
  fetchFn: AccountFetch,
  baseUrl: string,
  token: string,
  init: { method: "GET" | "DELETE" | "POST"; body?: string },
  read: (status: number, body: unknown, sentKey: boolean) => R | Failure,
  timeoutMs: number,
  path: string = ACCOUNT_PATH,
): Promise<R | Failure> {
  const got = await ask(
    fetchFn,
    baseUrl,
    token,
    path,
    // Every answer's body is read, a refusal too, so the host's is told apart here.
    { ...init, ownAnswer: () => true },
    timeoutMs,
    async (answer, { secure, sent }): Promise<R | Failure> => {
      const body: unknown = await answer.json().catch(() => null);
      // The host's own answer (server switched off) is not "already gone" or any refusal.
      if (isHostAnswer(answer.status, body ?? undefined))
        return { kind: "problem", message: SERVER_OFF };
      const result = read(answer.status, body, sent !== "");
      if (isFailure(result) && result.kind === "needs-key" && !secure)
        return { kind: "problem", message: NEEDS_HTTPS };
      return result;
    },
  );
  return unanswered(got) ? noAnswerProblem(got) : got;
}

function isFailure(value: unknown): value is Failure {
  const kind = (value as { kind?: unknown }).kind;
  return kind === "needs-key" || kind === "no-account" || kind === "problem";
}

function failure(status: number, body: unknown, sentKey: boolean): Failure {
  if (status === 401) return { kind: "needs-key", wrongKey: sentKey };
  if (status === 409) return { kind: "no-account" };
  if (status === 429) return { kind: "problem", message: TOO_MANY };
  if (status === 403)
    return { kind: "problem", message: "We couldn't accept that request. Reload the page." };
  const said = readableDetail(status, (body as { detail?: unknown } | null)?.detail);
  return { kind: "problem", message: said ?? errorText(status) };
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
        : { kind: "problem", message: BAD_ANSWER };
    },
    timeoutMs,
  );
}

export type LoadedData = { readonly kind: "ok"; readonly text: string } | Failure;

/** Everything kept for this account, as the text of the file to save. Never throws. */
export function loadData(
  fetchFn: AccountFetch,
  baseUrl: string,
  token: string,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<LoadedData> {
  return call<LoadedData>(
    fetchFn,
    baseUrl,
    token,
    { method: "GET" },
    (status, body, sentKey) => {
      if (status !== 200) return failure(status, body, sentKey);
      const file = body as { account?: unknown; kept?: unknown } | null;
      return typeof file?.account === "object" && Array.isArray(file.kept)
        ? { kind: "ok", text: `${JSON.stringify(file, null, 2)}\n` }
        : { kind: "problem", message: BAD_ANSWER };
    },
    timeoutMs,
    DATA_PATH,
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
        : { kind: "problem", message: BAD_ANSWER };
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
        : { kind: "problem", message: BAD_ANSWER };
    },
    timeoutMs,
    IMPORTS_PATH,
  );
}

export const LAST_SEASON_PATH = "/api/v1/last-season";

export type LoadedLastSeasons =
  { readonly kind: "ok"; readonly leagues: readonly LastSeasonOut[] } | Failure;

/** The ESPN leagues kept as their last season ended. Never throws. */
export function loadLastSeasons(
  fetchFn: AccountFetch,
  baseUrl: string,
  token: string,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<LoadedLastSeasons> {
  return call<LoadedLastSeasons>(
    fetchFn,
    baseUrl,
    token,
    { method: "GET" },
    (status, body, sentKey) => {
      if (status !== 200) return failure(status, body, sentKey);
      return Array.isArray(body)
        ? { kind: "ok", leagues: body as LastSeasonOut[] }
        : { kind: "problem", message: BAD_ANSWER };
    },
    timeoutMs,
    LAST_SEASON_PATH,
  );
}

/** Delete one of them. `league` is the server's code for it. Never throws. */
export function deleteLastSeason(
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
    `${LAST_SEASON_PATH}/${encodeURIComponent(league)}`,
  );
}

export const RECAPS_PATH = "/api/v1/recaps";

export type LoadedRecapLinks = { readonly kind: "ok"; readonly links: SharedLink[] } | Failure;

/** The week recaps this account made links to. Never throws. */
export function loadRecapLinks(
  fetchFn: AccountFetch,
  baseUrl: string,
  token: string,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<LoadedRecapLinks> {
  return call<LoadedRecapLinks>(
    fetchFn,
    baseUrl,
    token,
    { method: "GET" },
    (status, body, sentKey) => {
      if (status !== 200) return failure(status, body, sentKey);
      const links = (body as { links?: unknown } | null)?.links;
      return Array.isArray(links)
        ? { kind: "ok", links: links as SharedLink[] }
        : { kind: "problem", message: BAD_ANSWER };
    },
    timeoutMs,
    RECAPS_PATH,
  );
}

/** Take one link back. Never throws. */
export function deleteRecapLink(
  fetchFn: AccountFetch,
  baseUrl: string,
  token: string,
  id: string,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<ImportDeleted> {
  return call<ImportDeleted>(
    fetchFn,
    baseUrl,
    token,
    { method: "DELETE" },
    (status, body, sentKey) =>
      status === 204 ? { kind: "deleted" } : failure(status, body, sentKey),
    timeoutMs,
    `${RECAPS_PATH}/${encodeURIComponent(id)}`,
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
 * account. Never throws. */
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
        : { kind: "problem", message: BAD_ANSWER };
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

export const SIGN_OUT_OTHERS_PATH = "/auth/signout-others";

export type OthersSignedOut =
  | { readonly kind: "done"; readonly sessionsEnded: number; readonly phonesRemoved: number }
  | Failure;

/** End every other session of this account and stop alerts on all its phones; the session
 * asking stays signed in. Never throws. */
export function signOutOthers(
  fetchFn: AccountFetch,
  baseUrl: string,
  token: string,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<OthersSignedOut> {
  return call<OthersSignedOut>(
    fetchFn,
    baseUrl,
    token,
    { method: "POST" },
    (status, body, sentKey) => {
      if (status !== 200) return failure(status, body, sentKey);
      const value = body as { sessionsEnded?: unknown; phonesRemoved?: unknown } | null;
      const count = (n: unknown): n is number =>
        typeof n === "number" && Number.isInteger(n) && n >= 0;
      return count(value?.sessionsEnded) && count(value?.phonesRemoved)
        ? { kind: "done", sessionsEnded: value.sessionsEnded, phonesRemoved: value.phonesRemoved }
        : { kind: "problem", message: "That answer didn't make sense. Try again." };
    },
    timeoutMs,
    SIGN_OUT_OTHERS_PATH,
  );
}

export const SIGN_OUT_ONE_PATH = "/auth/signout-one";

/** `gone`: that sign-in had already ended. */
export type OneSignedOut = { readonly kind: "done" } | { readonly kind: "gone" } | Failure;

/** End one other sign-in of this account, by its number. Never throws. */
export function signOutOne(
  fetchFn: AccountFetch,
  baseUrl: string,
  token: string,
  session: number,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<OneSignedOut> {
  return call<OneSignedOut>(
    fetchFn,
    baseUrl,
    token,
    { method: "POST", body: JSON.stringify({ session }) },
    (status, body, sentKey) => {
      if (status === 204) return { kind: "done" };
      return status === 404 ? { kind: "gone" } : failure(status, body, sentKey);
    },
    timeoutMs,
    SIGN_OUT_ONE_PATH,
  );
}

export const YAHOO_ACCOUNT_PATH = "/api/v1/yahoo/account";

export type LoadedYahoo = { readonly kind: "ok"; readonly yahoo: YahooAccountOut } | Failure;

function readYahoo(status: number, body: unknown, sentKey: boolean): LoadedYahoo {
  if (status !== 200) return failure(status, body, sentKey);
  const value = body as Partial<YahooAccountOut> | null;
  return typeof value?.available === "boolean" && typeof value.connected === "boolean"
    ? {
        kind: "ok",
        yahoo: {
          available: value.available,
          connected: value.connected,
          connectedAt: typeof value.connectedAt === "string" ? value.connectedAt : null,
          savedMarks: typeof value.savedMarks === "number" ? value.savedMarks : 0,
        },
      }
    : { kind: "problem", message: BAD_ANSWER };
}

/** Whether a Yahoo account is, or can be, connected to this one. Never throws. */
export function loadYahoo(
  fetchFn: AccountFetch,
  baseUrl: string,
  token: string,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<LoadedYahoo> {
  const init = { method: "GET" } as const;
  return call(fetchFn, baseUrl, token, init, readYahoo, timeoutMs, YAHOO_ACCOUNT_PATH);
}

/** Disconnect Yahoo: the server forgets its permission and what it read. Never throws. */
export function disconnectYahoo(
  fetchFn: AccountFetch,
  baseUrl: string,
  token: string,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<LoadedYahoo> {
  const init = { method: "DELETE" } as const;
  return call(fetchFn, baseUrl, token, init, readYahoo, timeoutMs, YAHOO_ACCOUNT_PATH);
}

/** The address of Yahoo's own page where the person says yes. Never throws. */
export function startYahoo(
  fetchFn: AccountFetch,
  baseUrl: string,
  token: string,
  /** The page Yahoo's yes leads back to; a no always comes to the account page. */
  back: "account" | "league" = "account",
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<{ readonly kind: "go"; readonly url: string } | Failure> {
  return call<{ readonly kind: "go"; readonly url: string }>(
    fetchFn,
    baseUrl,
    token,
    { method: "POST" },
    (status, body, sentKey) => {
      if (status !== 200) return failure(status, body, sentKey);
      const url = (body as { url?: unknown } | null)?.url;
      return typeof url === "string" && url.startsWith("https://")
        ? { kind: "go", url }
        : { kind: "problem", message: BAD_ANSWER };
    },
    timeoutMs,
    `${YAHOO_ACCOUNT_PATH}/connect?back=${back}`,
  );
}
