/** Fetching a week's best players (`GET …/week-leaders`). No browser globals here. */
import type { WeekLeadersOut } from "../core/api.gen";
import { BAD_ANSWER } from "../core/words";
import {
  ESPN_404,
  failure,
  loadTransactions,
  LOAD_TIMEOUT_MS,
  notReady,
  request,
  type LeagueFetch,
} from "../league/load";
import { saysClosed, SCORES_LATER } from "../league/before-start";
import { SEASON_OVER_START } from "../league/season-over";
import type { Scoring, Source } from "../site/league-setup";

/** `null`: the latest week. 0: the season so far. */
export type Week = number | null;

export interface Asked {
  readonly week: Week;
  readonly scoring: Scoring;
  readonly source: Source;
  /** The Sleeper username; a Sleeper league can't be asked about without one. */
  readonly user: string | null;
}

export type Loaded =
  | { readonly kind: "ok"; readonly leaders: WeekLeadersOut; readonly note: string | null }
  | { readonly kind: "needs-key"; readonly wrongKey: boolean }
  | { readonly kind: "problem"; readonly message: string };

export const UNREAD = "The week's scores couldn't be read. Try again.";

/** The chosen league's own address, or null when the page has no league it can ask about. */
export function leaguePath({ week, source, user }: Asked): string | null {
  const query = new URLSearchParams(week === null ? {} : { week: String(week) });
  if (source.kind === "sleeper" && user !== null) {
    query.set("user", user);
    const id = encodeURIComponent(source.id);
    return `/api/v1/sleeper/leagues/${id}/week-leaders?${query}`;
  }
  if (source.kind === "espn") {
    return `/api/v1/espn/leagues/${encodeURIComponent(source.id)}/week-leaders?${query}`;
  }
  return null;
}

export function plainPath({ week, scoring }: Asked): string {
  const query = new URLSearchParams(week === null ? {} : { week: String(week) });
  query.set("scoring", scoring);
  return `/api/v1/week-leaders?${query}`;
}

function looksLikeLeaders(body: unknown): body is WeekLeadersOut {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return (
    typeof value.season === "number" && Array.isArray(value.positions) && Array.isArray(value.best)
  );
}

async function ask(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  path: string,
  timeoutMs: number,
): Promise<Loaded> {
  const got = await request<Loaded>(
    fetchFn,
    baseUrl,
    token,
    path,
    async (answer, sent) => {
      // A 409 says why in the server's own words (the season not begun, a week behind).
      if (answer.status === 409) {
        return {
          kind: "problem",
          message: notReady(await answer.json().catch(() => null)).message,
        };
      }
      if (answer.status !== 200) {
        return failure(answer.status, sent, path.includes("/espn/") ? ESPN_404 : UNREAD);
      }
      const body = await answer.json();
      if (!looksLikeLeaders(body)) return { kind: "problem", message: BAD_ANSWER };
      if (body.unread) return { kind: "problem", message: UNREAD };
      return { kind: "ok", leaders: body, note: null };
    },
    timeoutMs,
  );
  return got.kind === "stale" ? { kind: "problem", message: got.message } : got;
}

/** An ESPN week's answer says nothing of your own roster: your best possible of that week
 * is Lineup regret's. Left out when it can't be read or doesn't have the week. */
async function withEspnBest(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  leagueId: string,
  leaders: WeekLeadersOut,
  timeoutMs: number,
): Promise<WeekLeadersOut> {
  if (leaders.week === 0 || leaders.soFar || leaders.yours !== null) return leaders;
  const got = await loadTransactions(
    fetchFn,
    baseUrl,
    token,
    "espn",
    leagueId,
    undefined,
    timeoutMs,
  );
  if (got.kind !== "ok" || got.card.season !== leaders.season) return leaders;
  const team = got.card.regret?.teams.find((t) => t.team === got.card.mine);
  const found = team?.weeks.find((w) => w.week === leaders.week);
  return found === undefined ? leaders : { ...leaders, yours: found.best };
}

/** The league's answer, or everyone's with a note saying why it isn't the league's. Never
 * throws; each read gives up after `timeoutMs`. */
export async function loadLeaders(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  asked: Asked,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<Loaded> {
  const mine = leaguePath(asked);
  if (mine === null) return ask(fetchFn, baseUrl, token, plainPath(asked), timeoutMs);
  const got = await ask(fetchFn, baseUrl, token, mine, timeoutMs);
  if (got.kind === "ok" && asked.source.kind === "espn") {
    const id = asked.source.id;
    const leaders = await withEspnBest(fetchFn, baseUrl, token, id, got.leaders, timeoutMs);
    return { ...got, leaders };
  }
  if (got.kind !== "problem") return got;
  const all = await ask(fetchFn, baseUrl, token, plainPath(asked), timeoutMs);
  // A season not begun or ended isn't a failed read, nor is a league not read yet: said as they are.
  const asItIs =
    got.message === ESPN_404 ||
    got.message.startsWith("Your season starts") ||
    got.message.startsWith(SEASON_OVER_START);
  const note = saysClosed(got.message)
    ? SCORES_LATER
    : asItIs
      ? got.message
      : `Your league couldn't be read: ${got.message}`;
  return all.kind === "ok" ? { ...all, note } : all;
}
