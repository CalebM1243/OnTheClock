/** The team names of the person's own league, when they ask for them. */
import type { EspnPracticeLeague, SleeperLeagueTeams, TradeLeagueOut } from "../core/api.gen";
import { failure, LOAD_TIMEOUT_MS, request, type Failure, type LeagueFetch } from "../league/load";

export interface OwnLeague {
  readonly kind: "sleeper" | "espn";
  readonly id: string;
}

export type Names = { readonly kind: "ok"; readonly names: readonly string[] } | Failure;

const NOT_THERE = {
  sleeper: "Sleeper has no teams for that league.",
  espn: "Open your league on ESPN in Chrome with Handcuff on, then try again.",
};

function namesOf(league: OwnLeague, body: unknown): readonly string[] | null {
  const teams = (body as Partial<SleeperLeagueTeams | TradeLeagueOut> | null)?.teams;
  if (!Array.isArray(teams)) return null;
  if (league.kind === "espn") return (teams as TradeLeagueOut["teams"]).map((t) => t.label);
  return (teams as SleeperLeagueTeams["teams"]).map((t) => t.name ?? `Team ${t.roster}`);
}

/** An ESPN league has no weekly read before its season, which is when an order is drawn:
 * the teams' names are then the ones its league page gave for practice drafts. */
async function practiceNames(
  fetchFn: LeagueFetch,
  serverUrl: string,
  token: string,
  id: string,
): Promise<readonly string[]> {
  const got = await request<Names>(
    fetchFn,
    serverUrl,
    token,
    "/api/v1/practice/espn-leagues",
    async (answer, sent) => {
      if (answer.status !== 200) return failure(answer.status, sent, NOT_THERE.espn);
      const list = await answer.json();
      const found = Array.isArray(list)
        ? (list as Partial<EspnPracticeLeague>[]).find((one) => one.leagueId === id)
        : undefined;
      return { kind: "ok", names: found?.teamNames ?? [] };
    },
    LOAD_TIMEOUT_MS,
  );
  return got.kind === "ok" ? got.names : [];
}

export async function loadNames(
  fetchFn: LeagueFetch,
  serverUrl: string,
  token: string,
  league: OwnLeague,
): Promise<Names> {
  const id = encodeURIComponent(league.id);
  const page = league.kind === "sleeper" ? "teams" : "trade-league?rosters=true";
  const read = await request<Names>(
    fetchFn,
    serverUrl,
    token,
    `/api/v1/${league.kind}/leagues/${id}/${page}`,
    async (answer, sent) => {
      if (answer.status !== 200) return failure(answer.status, sent, NOT_THERE[league.kind]);
      const names = namesOf(league, await answer.json());
      return names === null
        ? { kind: "problem", message: "We couldn't read your league's teams." }
        : { kind: "ok", names };
    },
    LOAD_TIMEOUT_MS,
  );
  if (read.kind === "ok" || read.kind === "needs-key" || league.kind !== "espn") return read;
  const names = await practiceNames(fetchFn, serverUrl, token, league.id);
  return names.length > 0 ? { kind: "ok", names } : read;
}
