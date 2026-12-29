/**
 * The Steady page's one call: the list at a position, in the saved league's scoring where
 * there is a Sleeper or ESPN one, else in the scoring the setup says. No browser globals
 * here: the page passes its own `fetch`. It never throws, and gives up after a timeout.
 */
import { ask, noAnswerProblem, unanswered } from "../core/ask";
import type { SteadyListOut, SteadyRowOut } from "../core/api.gen";
import { BAD_ANSWER, NEEDS_HTTPS, TOO_MANY, errorText } from "../core/words";
import type { LeagueSetup } from "../site/league-setup";

export type SteadyFetch = (
  url: string,
  init: { headers: Record<string, string>; signal?: AbortSignal; credentials?: "same-origin" },
) => Promise<{ status: number; json(): Promise<unknown> }>;

export type Loaded =
  | {
      readonly kind: "ok";
      readonly list: SteadyListOut;
      readonly league: boolean;
      /** A league is connected but its own list couldn't be read. */
      readonly unread?: boolean;
    }
  | { readonly kind: "needs-key"; readonly wrongKey: boolean }
  | { readonly kind: "problem"; readonly message: string };

export const POSITIONS = ["QB", "RB", "WR", "TE", "K", "DEF"] as const;
export type Position = (typeof POSITIONS)[number];

export const TIMEOUT_MS = 30_000;

/** The league's own list, where the saved setup names one this page can ask about. */
export function leaguePath(setup: LeagueSetup, user: string, position: Position): string | null {
  const { source } = setup;
  if (source.kind === "espn")
    return `/api/v1/espn/leagues/${encodeURIComponent(source.id)}/steady?position=${position}`;
  if (source.kind !== "sleeper" || user === "") return null;
  const who = new URLSearchParams({ user, position });
  return `/api/v1/sleeper/leagues/${encodeURIComponent(source.id)}/steady?${who.toString()}`;
}

export function openPath(setup: LeagueSetup, position: Position): string {
  const scoring = setup.scoring === "std" ? "standard" : setup.scoring;
  return `/api/v1/steady?position=${position}&scoring=${scoring}`;
}

function looksLike(body: unknown): SteadyListOut | null {
  const list = body as SteadyListOut | null;
  return list !== null && typeof list === "object" && Array.isArray(list.players) ? list : null;
}

async function get(
  fetchFn: SteadyFetch,
  baseUrl: string,
  token: string,
  path: string,
  league: boolean,
): Promise<Loaded> {
  const got = await ask(
    fetchFn,
    baseUrl,
    token,
    path,
    { method: "GET" },
    TIMEOUT_MS,
    async (answer, { secure, sent }): Promise<Loaded> => {
      if (answer.status === 401 || answer.status === 403) {
        if (!secure) return { kind: "problem", message: NEEDS_HTTPS };
        return { kind: "needs-key", wrongKey: sent !== "" };
      }
      if (answer.status === 429) return { kind: "problem", message: TOO_MANY };
      if (answer.status !== 200) return { kind: "problem", message: errorText(answer.status) };
      const list = looksLike(await answer.json());
      return list === null
        ? { kind: "problem", message: BAD_ANSWER }
        : { kind: "ok", list, league };
    },
  );
  return unanswered(got) ? noAnswerProblem(got) : got;
}

/** The league's list; where the league can't be read, the open list in its scoring.
 * `season` asks for one of the two a page can switch between. */
export async function loadSteady(
  fetchFn: SteadyFetch,
  baseUrl: string,
  token: string,
  setup: LeagueSetup,
  user: string,
  position: Position,
  season: number | null = null,
): Promise<Loaded> {
  const which = season === null ? "" : `&season=${season}`;
  const everyone = openPath(setup, position) + which;
  const own = leaguePath(setup, user, position);
  if (own !== null) {
    const found = await get(fetchFn, baseUrl, token, own + which, true);
    if (found.kind !== "problem") return found;
    const open = await get(fetchFn, baseUrl, token, everyone, false);
    return open.kind === "ok" ? { ...open, unread: true } : open;
  }
  return get(fetchFn, baseUrl, token, everyone, false);
}

export type Sort = "steady" | "median" | 0 | 1 | 2;

/** How wide his usual range is beside his usual game: the less, the steadier. */
const spread = (row: SteadyRowOut): number =>
  row.median > 0 ? (row.high - row.low) / row.median : Number.POSITIVE_INFINITY;

const share = (row: SteadyRowOut, mark: number): number => (row.reached[mark] ?? 0) / row.games;

/** A new list in the order asked for; level players go by their usual game. */
export function sorted(rows: readonly SteadyRowOut[], sort: Sort): SteadyRowOut[] {
  const first = (a: SteadyRowOut, b: SteadyRowOut): number => {
    if (sort === "median") return 0;
    if (sort === "steady") return spread(a) === spread(b) ? 0 : spread(a) - spread(b);
    return share(b, sort) - share(a, sort);
  };
  return [...rows].sort((a, b) => first(a, b) || b.median - a.median);
}

const TEAM_LINES = {
  steadier: "Your best players have been steadier than most teams' in your league so far.",
  less: "Your best players have gone up and down more than most teams' in your league so far.",
  same: "Your best players have been about as steady as other teams' in your league so far.",
} as const;

export function teamLine(list: SteadyListOut): string | null {
  return list.team === null ? null : TEAM_LINES[list.team];
}

const SCORING_WORDS = { standard: "standard", half: "half-PPR", ppr: "PPR" } as const;

/** For a league that scores its own way, what last season is counted in. */
export function countedLine(list: SteadyListOut): string | null {
  return list.countedIn === null
    ? null
    : `Counted in ${SCORING_WORDS[list.countedIn]} scoring. Your league's scoring is different.`;
}

/** The line under the page's name. */
export function topLine(list: SteadyListOut | null): string {
  return list?.last && list.season !== null
    ? `How often each player gave a good week in the ${list.season} season.`
    : "How often each player has given a good week so far.";
}

/** Why there is nothing to list. */
export function emptyLine(list: SteadyListOut): string {
  if (!list.scored) return "No games to count yet. This opens once a season is under way.";
  const counted = list.weeks === 1 ? "1 week is" : `${list.weeks} weeks are`;
  return `A player shows here after ${list.fewest} games. ${counted} counted so far.`;
}
