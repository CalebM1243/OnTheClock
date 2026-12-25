/** Fetching a league's weekly playoff odds (`GET /api/v1/{platform}/leagues/{id}/playoff-odds`).
 * Sleeper: read by the server. ESPN: worked out from the extension's last read. */
import type { PlayoffOdds } from "../core/api.gen";
import { noPlayoffsSentence, startsSentence, twoWeekOddsSentence } from "./season-over";
import {
  failure,
  LOAD_TIMEOUT_MS,
  request,
  type Failure,
  type LeagueFetch,
  type Platform,
} from "./load";

export type LoadedOdds = { readonly kind: "ok"; readonly odds: PlayoffOdds } | Failure;

/** Why an ESPN league has no odds yet, and what to do. */
export const ESPN_ODDS_404 =
  "No playoff odds for this ESPN league yet. The extension sends the league's schedule " +
  "with its season history: open any page of the league on ESPN while signed in, give it " +
  "a minute, then press Try again. A server restart forgets the odds until then.";

const UNEXPECTED = "The server's answer wasn't what this page expects.";

export function looksLikeOdds(body: unknown): body is PlayoffOdds {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return (
    Array.isArray(value.weeks) &&
    Array.isArray(value.teams) &&
    Array.isArray(value.swings) &&
    typeof value.playoffTeams === "number"
  );
}

/** Who is asking: a Sleeper username (to find their team) or nothing. */
export interface OddsLeague {
  readonly platform: Platform;
  readonly leagueId: string;
  readonly username: string;
}

export function loadPlayoffOdds(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  league: OddsLeague,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<LoadedOdds> {
  const { platform, leagueId, username } = league;
  const user =
    platform === "sleeper" && username !== "" ? `?user=${encodeURIComponent(username)}` : "";
  const path = `/api/v1/${platform}/leagues/${encodeURIComponent(leagueId)}/playoff-odds${user}`;
  const notFound = platform === "sleeper" ? "That league wasn't found." : ESPN_ODDS_404;
  return request<LoadedOdds>(
    fetchFn,
    baseUrl,
    token,
    path,
    async (answer, sent) => {
      if (answer.status === 409) {
        const said: unknown = await answer.json().catch(() => null);
        const none = noPlayoffsSentence(said);
        if (none !== null) return { kind: "stale", message: none };
        const starts = startsSentence(said);
        if (starts !== null) return { kind: "stale", message: starts, waiting: true };
        const twoWeek = twoWeekOddsSentence(said);
        if (twoWeek !== null) return { kind: "stale", message: twoWeek, waiting: true };
        return {
          kind: "problem",
          message: "No regular-season week of this league has been played yet.",
        };
      }
      if (answer.status !== 200) {
        return failure(answer.status, sent, notFound);
      }
      const body = await answer.json();
      return looksLikeOdds(body)
        ? { kind: "ok", odds: body }
        : { kind: "problem", message: UNEXPECTED };
    },
    timeoutMs,
  );
}
