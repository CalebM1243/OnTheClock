/**
 * Sleeper gives a renewed league a new number every year. When the chosen league is over,
 * this finds this year's league among the user's: by the number it was renewed from, or,
 * after two renewals, by name and size. Nothing changes until the person taps.
 */
import type { SleeperUserLeague } from "../core/api.gen";
import { loadSleeperState } from "./draft-state";
import { loadUserLeagues, type LeagueFetch } from "./load";

export interface OldLeague {
  readonly leagueId: string;
  readonly name: string | null;
  /** Null: not known, so the name alone must fit. */
  readonly teams: number | null;
}

export type Renewal =
  /** This season's league names the chosen one, or (`sure` false) only looks like it. */
  | { readonly kind: "found"; readonly league: SleeperUserLeague; readonly sure: boolean }
  /** Several could be it: the person picks from their list. */
  | { readonly kind: "look" };

export function findRenewal(leagues: readonly SleeperUserLeague[], old: OldLeague): Renewal | null {
  const next = leagues.find((l) => l.previousLeagueId === old.leagueId);
  if (next !== undefined) return { kind: "found", league: next, sure: true };
  // Still listed: this is its own season, so nothing came after it yet.
  if (old.name === null || leagues.some((l) => l.leagueId === old.leagueId)) return null;
  const alike = leagues.filter(
    (l) =>
      typeof l.previousLeagueId === "string" &&
      l.name === old.name &&
      (old.teams === null || l.teams === old.teams),
  );
  const [only] = alike;
  if (only === undefined) return null;
  return alike.length === 1 ? { kind: "found", league: only, sure: false } : { kind: "look" };
}

export interface RenewalAsk {
  readonly fetch: LeagueFetch;
  readonly serverUrl: string;
  readonly token: string;
  readonly username: string;
  readonly old: OldLeague;
  /** The league is known to be over; otherwise it is read first. */
  readonly over: boolean;
}

/** One answer a league for each page visit. */
const asked = new WeakMap<LeagueFetch, Map<string, Promise<Renewal | null>>>();

async function ask(want: RenewalAsk): Promise<Renewal | null> {
  let { old } = want;
  if (!want.over) {
    const read = await loadSleeperState(want.fetch, want.serverUrl, want.token, old.leagueId);
    if (read?.state.kind !== "over") return null;
    old = { ...old, name: read.name ?? old.name, teams: read.teams ?? old.teams };
  }
  const list = await loadUserLeagues(want.fetch, want.serverUrl, want.token, want.username);
  return list.kind === "ok" ? findRenewal(list.leagues, old) : null;
}

export function checkRenewal(want: RenewalAsk): Promise<Renewal | null> {
  const kept = asked.get(want.fetch) ?? new Map<string, Promise<Renewal | null>>();
  asked.set(want.fetch, kept);
  const key = [want.serverUrl, want.token, want.username, want.old.leagueId].join("|");
  const found = kept.get(key) ?? ask(want);
  kept.set(key, found);
  return found;
}

/** Sleeper leagues are renewed between seasons: from September to December the league
 * being played is this year's, and nothing is asked. */
export function renewalSeason(now: number): boolean {
  return new Date(now).getMonth() < 8;
}
