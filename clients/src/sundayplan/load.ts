/**
 * One league's lineups for "Your Sunday": your lineup, and both where there is an
 * opponent. The same two answers its Lineup tab reads.
 */
import type { MyLeague } from "../league/all-leagues";
import { loadBoth } from "../league/both-load";
import { loadLineup } from "../league/lineup-load";
import { TOO_MANY, type LeagueFetch } from "../league/load";
import { weekOf, type Week } from "./model";

export type Read =
  | { readonly kind: "in"; readonly week: Week }
  /** Nothing to count: the season is over, or you are knocked out of it. */
  | { readonly kind: "out" }
  | { readonly kind: "lost" | "busy" };

interface Server {
  readonly fetch: LeagueFetch;
  readonly serverUrl: string;
  readonly token: string;
}

const failed = (answer: { kind: string; message?: string; over?: boolean }): Read => {
  if (answer.message === TOO_MANY) return { kind: "busy" };
  return { kind: answer.over === true ? "out" : "lost" };
};

/** `week` is the week the games are of: another week's lineup belongs to other games. Never
 * throws. */
export async function readLeague(at: Server, league: MyLeague, week: number): Promise<Read> {
  const { fetch, serverUrl, token } = at;
  const { platform, leagueId, username } = league;
  const got = await loadLineup(fetch, serverUrl, token, platform, leagueId, username);
  if (got.kind !== "ok") return failed(got);
  const { lineup } = got;
  if (lineup.knockedOut) return { kind: "out" };
  if (lineup.week !== week) return { kind: "lost" };
  if (lineup.opponent === null || lineup.survive) {
    return { kind: "in", week: weekOf(league, lineup, null) };
  }
  const both = await loadBoth(fetch, serverUrl, token, platform, leagueId, username);
  if (both.kind !== "ok") return failed(both);
  return { kind: "in", week: weekOf(league, lineup, both.both) };
}
