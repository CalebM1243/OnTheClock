/**
 * The trade analyzer's calls: the league's teams and players
 * (`GET /api/v1/{platform}/leagues/{league}/trade-league`), one proposed trade
 * (`POST .../trade-analysis`) and, on Sleeper, the trades worth offering
 * (`POST .../trade-ideas`). Read-only: none ever proposes a trade on the platform.
 * No browser globals here: the page passes its own `fetch`.
 */
import { readableDetail, siteDown } from "../site/problem-words";
import { ask, noAnswerProblem, unanswered } from "../core/ask";
import { BAD_ANSWER, NEEDS_HTTPS, errorText } from "../core/words";
import type {
  OfferIn,
  OffersOut,
  TradeAnalysisOut,
  TradeEvenOut,
  TradeEvenRequest,
  TradeIdeasOut,
  TradeLeagueOut,
  TradeRequest,
  TradeThreeOut,
  TradeThreeRequest,
} from "../core/api.gen";
import {
  ESPN_404,
  ESPN_EXPIRED,
  CONNECT_YAHOO,
  connectYahoo,
  LOAD_TIMEOUT_MS,
  notReady,
  YAHOO_404,
  type LeagueFetch,
  type Platform,
  yahooIsDown,
  YAHOO_DOWN,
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

const UNEXPECTED = BAD_ANSWER;

async function call(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  path: string,
  body: string | null,
  timeoutMs: number,
  method?: "PUT" | "DELETE",
): Promise<{ status: number; json: unknown; sent: string } | Problem> {
  const got = await ask(
    fetchFn,
    baseUrl,
    token,
    path,
    {
      ...(method !== undefined ? { method } : body === null ? {} : { method: "POST" }),
      ...(body === null ? {} : { body }),
    },
    timeoutMs,
    async (answer, { secure, sent }) => {
      if (answer.status === 401 && !secure)
        return { kind: "problem", message: NEEDS_HTTPS } as const;
      if (answer.status === CONNECT_YAHOO)
        return connectYahoo(await answer.json().catch(() => null));
      const json = [200, 409, 422, 503].includes(answer.status)
        ? await answer.json().catch(() => null)
        : null;
      return { status: answer.status, json, sent };
    },
  );
  return unanswered(got) ? noAnswerProblem(got) : got;
}

const NOT_FOUND: Record<Platform, string> = {
  espn: ESPN_404,
  sleeper: "That league, or your team in it, wasn't found.",
  yahoo: YAHOO_404,
};

function failure(status: number, sent: string, json: unknown, platform: Platform): Problem {
  switch (status) {
    case 401:
      return { kind: "needs-key", wrongKey: sent !== "" };
    case 404:
      return {
        kind: "problem",
        message: NOT_FOUND[platform],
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
      if (yahooIsDown(status, json)) return { kind: "problem", message: YAHOO_DOWN };
      return { kind: "problem", message: siteDown(status, detail(json)) ?? errorText(status) };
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

/** Every team and its players. `username` (Sleeper) marks the person's own team.
 * A finished Sleeper league's rosters are for looking back: only a page that asks
 * (`lookBack`) gets them; every other one hears that the season is over. An ESPN league's
 * teams are given after its season too, unless `trading`: there is nothing left to trade
 * then, and the Trades tab says so. */
export async function loadTradeLeague(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  platform: Platform,
  leagueId: string,
  username: string | null,
  timeoutMs = LOAD_TIMEOUT_MS,
  lookBack = false,
  trading = false,
): Promise<LoadedTradeLeague> {
  const user =
    platform === "sleeper" && username !== null ? `?user=${encodeURIComponent(username)}` : "";
  const rosters = platform === "espn" && !trading ? "?rosters=true" : "";
  const path = `${base(platform, leagueId)}/trade-league${user}${rosters}`;
  const got = await call(fetchFn, baseUrl, token, path, null, timeoutMs);
  if ("kind" in got) return got;
  if (got.status !== 200) return failure(got.status, got.sent, got.json, platform);
  if (!looksLikeTradeLeague(got.json)) return { kind: "problem", message: UNEXPECTED };
  const { over } = got.json;
  if (over !== undefined && over !== null && !lookBack) return { kind: "over", message: over };
  return { kind: "ok", league: got.json };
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

export type LoadedThree = { readonly kind: "ok"; readonly answer: TradeThreeOut } | Problem;

/** What a trade between three teams does to each (`POST .../trade-three`, Sleeper). */
export async function analyzeThree(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  platform: Platform,
  leagueId: string,
  trade: TradeThreeRequest,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<LoadedThree> {
  const path = `${base(platform, leagueId)}/trade-three`;
  const got = await call(fetchFn, baseUrl, token, path, JSON.stringify(trade), timeoutMs);
  if ("kind" in got) return got;
  if (got.status !== 200) return failure(got.status, got.sent, got.json, platform);
  const sides = (got.json as { sides?: unknown } | null)?.sides;
  return Array.isArray(sides) && sides.length === 3
    ? { kind: "ok", answer: got.json as TradeThreeOut }
    : { kind: "problem", message: UNEXPECTED };
}

export type LoadedTradeEven = { readonly kind: "ok"; readonly even: TradeEvenOut } | Problem;

/** One player who would bring this trade closer to even (`POST .../trade-even`). */
export async function loadTradeEven(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  platform: Platform,
  leagueId: string,
  asked: TradeEvenRequest,
  timeoutMs = IDEAS_TIMEOUT_MS,
): Promise<LoadedTradeEven> {
  const path = `${base(platform, leagueId)}/trade-even`;
  const got = await call(fetchFn, baseUrl, token, path, JSON.stringify(asked), timeoutMs);
  if ("kind" in got) return got;
  if (got.status !== 200) return failure(got.status, got.sent, got.json, platform);
  const players = (got.json as { players?: unknown } | null)?.players;
  return Array.isArray(players)
    ? { kind: "ok", even: got.json as TradeEvenOut }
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
  wants: string | null = null,
  keep: readonly string[] = [],
): Promise<LoadedTradeIdeas> {
  const path = `${base(platform, leagueId)}/trade-ideas`;
  // A player named to give is not also kept; a named player wins over a position.
  const kept = keep.filter((id) => named?.kind !== "give" || id !== named.playerId);
  const body = JSON.stringify({
    team: teamId,
    ...(named === null ? {} : { [named.kind]: named.playerId }),
    ...(named === null && wants !== null ? { wants } : {}),
    ...(kept.length === 0 ? {} : { keep: kept }),
  });
  const got = await call(fetchFn, baseUrl, token, path, body, timeoutMs);
  if ("kind" in got) return got;
  if (got.status === 503) {
    const said = siteDown(got.status, detail(got.json));
    return { kind: "problem", message: said ?? "We couldn't look for trades just now." };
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

/** "+12.5" / "−3.0": a points change with its sign (a true minus sign, not a hyphen). What
 * rounds to nothing has no sign. */
export function signed(value: number): string {
  const rounded = Math.abs(value).toFixed(1);
  if (Number(rounded) === 0) return rounded;
  return value > 0 ? `+${rounded}` : `−${rounded}`;
}

export const OFFERS_SIGNED_IN = "Offers are kept for signed-in accounts only.";

export type Done = { readonly kind: "ok" } | Problem;

/** What the person marked in this league; null when it can't be read now. */
export async function loadTradeOffers(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  platform: Platform,
  leagueId: string,
  teamId: string,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<OffersOut | null> {
  const path = `${base(platform, leagueId)}/trade-offers?team=${encodeURIComponent(teamId)}`;
  const got = await call(fetchFn, baseUrl, token, path, null, timeoutMs);
  if ("kind" in got || got.status !== 200) return null;
  return looksLikeOffers(got.json) ? got.json : null;
}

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
