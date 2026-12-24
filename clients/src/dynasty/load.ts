/**
 * The dynasty trade page's two calls: the value chart
 * (`GET /api/v1/dynasty/trade-values?format=`) and a trade's check
 * (`POST /api/v1/dynasty/trade-check`). No browser globals here: the page passes its
 * own `fetch`. Neither ever throws, and each gives up after a timeout.
 */
import { hostAnswered, SERVER_OFF } from "../core/host-answer";
import type { TradeFormat, DynastyTradeOut, DynastyTradeValues } from "../core/api.gen";
import { checkServerUrl } from "../core/server-url";
import { NEEDS_HTTPS } from "../stats/load";

export type DynastyFetch = (
  url: string,
  init: {
    method?: "GET" | "POST";
    headers: Record<string, string>;
    body?: string;
    signal?: AbortSignal;
    credentials?: "same-origin";
  },
) => Promise<{ status: number; json(): Promise<unknown> }>;

type Failure =
  | { readonly kind: "needs-key"; readonly wrongKey: boolean }
  | { readonly kind: "problem"; readonly message: string };

export type LoadedValues = { readonly kind: "ok"; readonly values: DynastyTradeValues } | Failure;
export type Checked = { readonly kind: "ok"; readonly trade: DynastyTradeOut } | Failure;

export const VALUES_PATH = "/api/v1/dynasty/trade-values";
export const CHECK_PATH = "/api/v1/dynasty/trade-check";
export const TIMEOUT_MS = 20_000;
const UNEXPECTED = "The server's answer wasn't what this page expects.";

export interface PickChoice {
  readonly season: number;
  readonly round: number;
  /** `null`: the slot isn't known yet (the round's average). */
  readonly slot: number | null;
}

export interface SideChoice {
  readonly players: readonly string[];
  readonly picks: readonly PickChoice[];
}

type Answer = { status: number; json(): Promise<unknown> };

async function call<R>(
  fetchFn: DynastyFetch,
  baseUrl: string,
  token: string,
  path: string,
  body: unknown,
  read: (body: unknown) => R | null,
  timeoutMs: number,
): Promise<R | Failure> {
  const secure = checkServerUrl(baseUrl).ok;
  const headers: Record<string, string> = { Accept: "application/json" };
  if (token !== "" && secure) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const init: Parameters<DynastyFetch>[1] = {
      method: body === undefined ? "GET" : "POST",
      headers,
      signal: controller.signal,
      credentials: "same-origin",
    };
    if (body !== undefined) init.body = JSON.stringify(body);
    const answer = await fetchFn(baseUrl + path, init);
    if (await hostAnswered(answer)) return { kind: "problem", message: SERVER_OFF };
    const result = await readAnswer(answer, secure ? token : "", read);
    return isFailure(result) && result.kind === "needs-key" && !secure
      ? { kind: "problem", message: NEEDS_HTTPS }
      : result;
  } catch {
    return { kind: "problem", message: "Couldn't reach the server. Try again in a moment." };
  } finally {
    clearTimeout(timer);
  }
}

function isFailure(value: unknown): value is Failure {
  const kind = (value as { kind?: unknown }).kind;
  return kind === "needs-key" || kind === "problem";
}

async function readAnswer<R>(
  answer: Answer,
  token: string,
  read: (body: unknown) => R | null,
): Promise<R | Failure> {
  if (answer.status === 200) {
    const result = read(await answer.json());
    return result ?? { kind: "problem", message: UNEXPECTED };
  }
  return failure(answer.status, token);
}

export function failure(status: number, token: string): Failure {
  switch (status) {
    case 401:
      return { kind: "needs-key", wrongKey: token !== "" };
    case 422:
      return { kind: "problem", message: "The server couldn't read that trade." };
    case 429:
      return { kind: "problem", message: "Too many tries from here. Wait a minute." };
    case 503:
      return {
        kind: "problem",
        message: "The dynasty list can't be read right now. Try again in a minute.",
      };
    default:
      return { kind: "problem", message: `The server answered ${status}.` };
  }
}

/** The chart for one format. */
export function loadValues(
  fetchFn: DynastyFetch,
  baseUrl: string,
  token: string,
  format: TradeFormat,
  timeoutMs = TIMEOUT_MS,
): Promise<LoadedValues> {
  return call<LoadedValues>(
    fetchFn,
    baseUrl,
    token,
    `${VALUES_PATH}?format=${encodeURIComponent(format)}`,
    undefined,
    (body) => (looksLikeValues(body) ? { kind: "ok", values: body } : null),
    timeoutMs,
  );
}

/** Value both sides of a trade. */
export function checkTrade(
  fetchFn: DynastyFetch,
  baseUrl: string,
  token: string,
  format: TradeFormat,
  sides: readonly [SideChoice, SideChoice],
  timeoutMs = TIMEOUT_MS,
): Promise<Checked> {
  const body = {
    format,
    sides: sides.map((side) => ({
      players: side.players,
      picks: side.picks.map((pick) => ({
        season: pick.season,
        round: pick.round,
        slot: pick.slot,
      })),
    })),
  };
  return call<Checked>(
    fetchFn,
    baseUrl,
    token,
    CHECK_PATH,
    body,
    (answer) => (looksLikeTrade(answer) ? { kind: "ok", trade: answer } : null),
    timeoutMs,
  );
}

export function looksLikeValues(body: unknown): body is DynastyTradeValues {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return (
    Array.isArray(value.players) &&
    Array.isArray(value.picks) &&
    Array.isArray(value.margins) &&
    typeof value.horizon === "number"
  );
}

export function looksLikeTrade(body: unknown): body is DynastyTradeOut {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return (
    Array.isArray(value.sides) &&
    value.sides.length === 2 &&
    typeof value.lead === "number" &&
    Array.isArray(value.unknown)
  );
}
