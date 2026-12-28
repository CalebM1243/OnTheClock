/** The team names of the person's own league, when they ask for them. */
import type { SleeperLeagueTeams, TradeLeagueOut } from "../core/api.gen";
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

export function loadNames(
  fetchFn: LeagueFetch,
  serverUrl: string,
  token: string,
  league: OwnLeague,
): Promise<Names> {
  const id = encodeURIComponent(league.id);
  const page = league.kind === "sleeper" ? "teams" : "trade-league";
  return request<Names>(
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
}
