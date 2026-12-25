/**
 * The trade analyzer's calls: the league's teams and players
 * (`GET /api/v1/{platform}/leagues/{league}/trade-league`), one proposed trade
 * (`POST .../trade-analysis`) and, on Sleeper, the trades worth offering
 * (`POST .../trade-ideas`). Read-only: none ever proposes a trade on the platform.
 * No browser globals here: the page passes its own `fetch`.
 */
import { readableDetail } from "../site/problem-words";
import { hostAnswered, SERVER_OFF } from "../core/host-answer";
import type {
  OfferIn,
  OffersOut,
  TradeAnalysisOut,
  TradeIdeasOut,
  TradeLeagueOut,
  TradeRequest,
} from "../core/api.gen";
import { checkServerUrl } from "../core/server-url";
import { NEEDS_HTTPS } from "../stats/load";
import {
  ESPN_404,
  ESPN_EXPIRED,
  LOAD_TIMEOUT_MS,
  notReady,
  type LeagueFetch,
  type Platform,
} from "./load";

/** The server gives up looking for ideas after 30 seconds; wait a little longer. */
export const IDEAS_TIMEOUT_MS = 40_000;

type Problem =
  | { readonly kind: "needs-key"; readonly wrongKey: boolean }
  | { readonly kind: "problem"; readonly message: string; readonly waiting?: true }
  /** Not a failure: the league's season is over (the server's own sentence). */
  | { readonly kind: "over"; readonly message: string };

export type LoadedTradeLeague = { readonly kind: "ok"; readonly league: TradeLeagueOut } | Problem;
export type LoadedTradeIdeas = { readonly kind: "ok"; readonly found: TradeIdeasOut } | Problem;
export type LoadedTrade = { readonly kind: "ok"; readonly analysis: TradeAnalysisOut } | Problem;

const UNEXPECTED = "The server's answer wasn't what this page expects.";
const UNREACHABLE = "Couldn't reach the server. Try again in a moment.";

async function call(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  path: string,
  body: string | null,
  timeoutMs: number,
  method?: "PUT" | "DELETE",
): Promise<{ status: number; json: unknown; sent: string } | Problem> {
  const secure = checkServerUrl(baseUrl).ok;
  const headers: Record<string, string> = { Accept: "application/json" };
  if (token !== "" && secure) headers.Authorization = `Bearer ${token}`;
  if (body !== null) headers["Content-Type"] = "application/json";
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const answer = await fetchFn(`${baseUrl}${path}`, {
      headers,
      signal: controller.signal,
      credentials: "same-origin",
      ...(method !== undefined
        ? { method, ...(body === null ? {} : { body }) }
        : body === null
          ? {}
          : { method: "POST" as const, body }),
    });
    if (answer.status === 401 && !secure) return { kind: "problem", message: NEEDS_HTTPS };
    if (await hostAnswered(answer)) return { kind: "problem", message: SERVER_OFF };
    const json =
      answer.status === 200 || answer.status === 422 || answer.status === 409
        ? await answer.json().catch(() => null)
        : null;
    return { status: answer.status, json, sent: secure ? token : "" };
  } catch {
    return { kind: "problem", message: UNREACHABLE };
  } finally {
    clearTimeout(timer);
  }
}

function failure(status: number, sent: string, json: unknown, platform: Platform): Problem {
  switch (status) {
    case 401:
      return { kind: "needs-key", wrongKey: sent !== "" };
    case 404:
      return {
        kind: "problem",
        message: platform === "espn" ? ESPN_404 : "That league, or your team in it, wasn't found.",
      };
    case 410:
      return { kind: "problem", message: ESPN_EXPIRED };
    case 409:
      return notReadyProblem(json);
    case 422:
      return {
        kind: "problem",
        message: readableDetail(status, detail(json)) ?? "That trade can't be analyzed.",
      };
    case 429:
      return { kind: "problem", message: "Too many tries from here. Wait a minute." };
    default:
      return { kind: "problem", message: `The server answered ${status}. Try again soon.` };
  }
}

function notReadyProblem(json: unknown): Problem {
  const said = notReady(json);
  if (said.mode === "over") return { kind: "over", message: said.message };
  return said.mode === "waiting"
    ? { kind: "problem", message: said.message, waiting: true }
    : { kind: "problem", message: said.message };
}

/** The server's reason for refusing a trade, when it is a plain sentence. */
function detail(json: unknown): string | null {
  const text = (json as { detail?: unknown } | null)?.detail;
  if (typeof text !== "string" || text.length > 120) return null;
  return text.charAt(0).toUpperCase() + text.slice(1) + ".";
}

function base(platform: Platform, leagueId: string): string {
  return `/api/v1/${platform}/leagues/${encodeURIComponent(leagueId)}`;
}

/** Every team and its players. `username` (Sleeper) marks the person's own team. */
export async function loadTradeLeague(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  platform: Platform,
  leagueId: string,
  username: string | null,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<LoadedTradeLeague> {
  const user =
    platform === "sleeper" && username !== null ? `?user=${encodeURIComponent(username)}` : "";
  const path = `${base(platform, leagueId)}/trade-league${user}`;
  const got = await call(fetchFn, baseUrl, token, path, null, timeoutMs);
  if ("kind" in got) return got;
  if (got.status !== 200) return failure(got.status, got.sent, got.json, platform);
  return looksLikeTradeLeague(got.json)
    ? { kind: "ok", league: got.json }
    : { kind: "problem", message: UNEXPECTED };
}

/** What the trade does to both teams. */
export async function analyzeTrade(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  platform: Platform,
  leagueId: string,
  trade: TradeRequest,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<LoadedTrade> {
  const path = `${base(platform, leagueId)}/trade-analysis`;
  const got = await call(fetchFn, baseUrl, token, path, JSON.stringify(trade), timeoutMs);
  if ("kind" in got) return got;
  if (got.status !== 200) return failure(got.status, got.sent, got.json, platform);
  return looksLikeAnalysis(got.json)
    ? { kind: "ok", analysis: got.json }
    : { kind: "problem", message: UNEXPECTED };
}

/** A player the person asked offers for: one to get (on another team) or to give (theirs). */
export interface NamedPlayer {
  readonly kind: "get" | "give";
  readonly playerId: string;
  readonly name: string;
}

/** The trades worth offering for `teamId`, or only those that get / give `named`. */
export async function loadTradeIdeas(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  platform: Platform,
  leagueId: string,
  teamId: string,
  timeoutMs = IDEAS_TIMEOUT_MS,
  named: NamedPlayer | null = null,
): Promise<LoadedTradeIdeas> {
  const path = `${base(platform, leagueId)}/trade-ideas`;
  const body = JSON.stringify(
    named === null ? { team: teamId } : { team: teamId, [named.kind]: named.playerId },
  );
  const got = await call(fetchFn, baseUrl, token, path, body, timeoutMs);
  if ("kind" in got) return got;
  if (got.status === 503) {
    return { kind: "problem", message: "The server couldn't look for trades just now." };
  }
  if (got.status !== 200) return failure(got.status, got.sent, got.json, platform);
  return looksLikeIdeas(got.json)
    ? { kind: "ok", found: got.json }
    : { kind: "problem", message: UNEXPECTED };
}

export function looksLikeIdeas(body: unknown): body is TradeIdeasOut {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return (
    typeof value.hidden === "boolean" &&
    Array.isArray(value.ideas) &&
    (value.offers === undefined || looksLikeOffers(value.offers)) &&
    value.ideas.every(
      (i) =>
        typeof i === "object" &&
        i !== null &&
        Array.isArray((i as Record<string, unknown>).gives) &&
        Array.isArray((i as Record<string, unknown>).gets) &&
        Array.isArray((i as Record<string, unknown>).drops),
    )
  );
}

function looksLikeOffers(body: unknown): body is OffersOut {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return typeof value.available === "boolean" && Array.isArray(value.offers);
}

export function looksLikeTradeLeague(body: unknown): body is TradeLeagueOut {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return (
    typeof value.week === "number" &&
    typeof value.weeksCounted === "number" &&
    Array.isArray(value.teams) &&
    value.teams.every(
      (t) =>
        typeof t === "object" &&
        t !== null &&
        typeof (t as Record<string, unknown>).teamId === "string" &&
        Array.isArray((t as Record<string, unknown>).players),
    )
  );
}

export function looksLikeAnalysis(body: unknown): body is TradeAnalysisOut {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return Array.isArray(value.sides) && value.sides.length === 2 && typeof value.week === "number";
}

/** "+12.5" / "-3.0": a points change with its sign. */
export function signed(value: number): string {
  const rounded = value.toFixed(1);
  return value > 0 ? `+${rounded}` : rounded;
}

export const OFFERS_SIGNED_IN = "Offers are kept for signed-in accounts only.";

export type Done = { readonly kind: "ok" } | Problem;

/** Say what happened to an idea (or an analyzed trade): offered, accepted, refused or not
 * interested. The app never sends an offer; this only remembers what the person did. */
export async function markTradeOffer(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  platform: Platform,
  leagueId: string,
  offer: OfferIn,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<Done> {
  const path = `${base(platform, leagueId)}/trade-offers`;
  const got = await call(fetchFn, baseUrl, token, path, JSON.stringify(offer), timeoutMs, "PUT");
  if ("kind" in got) return got;
  if (got.status === 403) return { kind: "problem", message: OFFERS_SIGNED_IN };
  if (got.status !== 200) return failure(got.status, got.sent, got.json, platform);
  return { kind: "ok" };
}

/** Take a mark back: the idea can be shown again. */
export async function undoTradeOffer(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  platform: Platform,
  leagueId: string,
  id: string,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<Done> {
  const path = `${base(platform, leagueId)}/trade-offers/${encodeURIComponent(id)}`;
  const got = await call(fetchFn, baseUrl, token, path, null, timeoutMs, "DELETE");
  if ("kind" in got) return got;
  if (got.status === 403) return { kind: "problem", message: OFFERS_SIGNED_IN };
  if (got.status !== 204) return failure(got.status, got.sent, got.json, platform);
  return { kind: "ok" };
}
