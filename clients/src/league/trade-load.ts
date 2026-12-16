/**
 * The trade analyzer's two calls: the league's teams and players
 * (`GET /api/v1/{platform}/leagues/{league}/trade-league`) and one proposed trade
 * (`POST .../trade-analysis`). Read-only: neither ever proposes a trade on the platform.
 * No browser globals here: the page passes its own `fetch`.
 */
import type { TradeAnalysisOut, TradeLeagueOut, TradeRequest, TradeSideOut } from "../core/api.gen";
import { checkServerUrl } from "../core/server-url";
import { NEEDS_HTTPS } from "../stats/load";
import { ESPN_404, LOAD_TIMEOUT_MS, type LeagueFetch, type Platform } from "./load";

type Problem =
  | { readonly kind: "needs-key"; readonly wrongKey: boolean }
  | { readonly kind: "problem"; readonly message: string };

export type LoadedTradeLeague = { readonly kind: "ok"; readonly league: TradeLeagueOut } | Problem;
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
      ...(body === null ? {} : { method: "POST" as const, body }),
    });
    if (answer.status === 401 && !secure) return { kind: "problem", message: NEEDS_HTTPS };
    const json = answer.status === 200 || answer.status === 422 ? await answer.json() : null;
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
    case 409:
      return { kind: "problem", message: "Trades are analyzed during the regular season." };
    case 422:
      return { kind: "problem", message: detail(json) ?? "That trade can't be analyzed." };
    case 429:
      return { kind: "problem", message: "Too many tries from here. Wait a minute." };
    default:
      return { kind: "problem", message: `The server answered ${status}. Try again soon.` };
  }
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

/** "48%" for a share. */
export function percent(share: number): string {
  return `${Math.round(share * 100)}%`;
}

/** "+13 pts" / "-4 pts" / "no change" for a change in percentage points. */
export function oddsChange(before: number, after: number): string {
  const change = Math.round((after - before) * 100);
  if (change === 0) return "no change";
  return `${change > 0 ? "+" : ""}${change} pts`;
}

/** "+12.5" / "-3.0": a points change with its sign. */
export function signed(value: number): string {
  const rounded = value.toFixed(1);
  return value > 0 ? `+${rounded}` : rounded;
}

/** A sentence on how the trade's lineup effect differs from simply adding up the
 * players' points, or "" when the two roughly agree. */
export function lineupNote(side: TradeSideOut): string {
  const gap = side.delta - side.naiveDelta;
  if (Math.abs(gap) < Math.max(5, 0.25 * Math.abs(side.naiveDelta))) return "";
  const sum = signed(side.naiveDelta);
  return gap < 0
    ? `Adding up the players' points says ${sum}, but the starting lineup only changes by ${signed(side.delta)}: some of what comes in would sit on the bench.`
    : `Adding up the players' points says ${sum}, but the starting lineup changes by ${signed(side.delta)}: some of what goes out was sitting on the bench.`;
}
