/**
 * The person's own players, for the team names page: the teams of the league chosen on the
 * League page (`GET .../trade-league`), and the names of the one marked as theirs.
 */
import { loadRemembered, type TextStore } from "../dashboard/remembered";
import { PLAYERS_LATER, saysClosed } from "../league/before-start";
import { chosenLeague, loadPlatform } from "../league/choice";
import { chosenEspnLeague } from "../league/espn-choice";
import type { LeagueFetch, Platform } from "../league/load";
import { loadTradeLeague } from "../league/trade-load";

export interface Chosen {
  readonly platform: Platform;
  readonly leagueId: string;
  readonly username: string | null;
}

export function chosenHere(store: TextStore): Chosen | null {
  const platform = loadPlatform(store);
  if (platform === "espn") {
    const leagueId = chosenEspnLeague(store);
    return leagueId === null ? null : { platform, leagueId, username: null };
  }
  const choice = chosenLeague(store, platform);
  return choice === null
    ? null
    : { platform, leagueId: choice.leagueId, username: choice.username };
}

export type Roster =
  | { readonly kind: "ok"; readonly players: readonly string[] }
  | { readonly kind: "needs-key" }
  /** `yet`: the league has no players yet (not drafted, or not begun). */
  | {
      readonly kind: "none";
      readonly message: string;
      readonly yet?: true;
      readonly failed?: true;
    };

export const NO_TEAM = "We couldn't tell which team is yours in this league.";
export const NO_PLAYERS = "Your team has no players yet.";

export interface Reading {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
}

export async function loadRoster(reading: Reading, chosen: Chosen): Promise<Roster> {
  const { fetch, serverUrl, storage } = reading;
  const { platform, leagueId, username } = chosen;
  const { token } = loadRemembered(storage);
  const read = await loadTradeLeague(fetch, serverUrl, token, platform, leagueId, username);
  if (read.kind === "needs-key") return { kind: "needs-key" };
  if (read.kind !== "ok") {
    if (read.kind !== "problem" || read.waiting !== true) {
      const failed = read.kind === "problem" ? ({ failed: true } as const) : {};
      return { kind: "none", message: read.message, ...failed };
    }
    const message = saysClosed(read.message) ? PLAYERS_LATER : read.message;
    return { kind: "none", message, yet: true };
  }
  const mine = read.league.teams.find((team) => team.mine);
  if (mine === undefined) return { kind: "none", message: NO_TEAM };
  // A defense is a club, not a surname.
  const players = mine.players.filter((p) => p.position !== "DEF").map((p) => p.name);
  if (players.length === 0) return { kind: "none", message: NO_PLAYERS, yet: true };
  return { kind: "ok", players };
}
