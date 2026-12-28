/**
 * Who has each ranked player in the chosen league, from the league's teams (the Trades
 * page's read). Sleeper's players match by number; ESPN numbers its players its own way, so
 * there they match by name and position. A read that fails marks nobody.
 */
import type { TextStore } from "../dashboard/remembered";
import { loadChoice, loadPlatform } from "../league/choice";
import { chosenEspnLeague } from "../league/espn-choice";
import type { LeagueFetch } from "../league/load";
import { loadTradeLeague } from "../league/trade-load";

export type Mark = "yours" | "free";
type Site = "sleeper" | "espn";
export type Whose = (player: {
  readonly playerId: string;
  readonly name: string;
  readonly position: string;
}) => Mark | null;

const byName = (name: string, position: string): string =>
  `${name.toLowerCase().replace(/[^a-z0-9]/g, "")}|${position}`;

/** The league this browser looked at last (Sleeper's or ESPN's; Yahoo's aren't marked). */
function chosen(storage: TextStore): { platform: Site; leagueId: string; user: string } | null {
  const last = loadPlatform(storage);
  const sites: readonly Site[] = last === "espn" ? ["espn", "sleeper"] : ["sleeper", "espn"];
  for (const platform of sites) {
    if (platform === "espn") {
      const leagueId = chosenEspnLeague(storage);
      if (leagueId !== null) return { platform, leagueId, user: "" };
    } else {
      const choice = loadChoice(storage);
      if (choice !== null) return { platform, leagueId: choice.leagueId, user: choice.username };
    }
  }
  return null;
}

export async function loadWhose(
  storage: TextStore,
  fetch: LeagueFetch,
  serverUrl: string,
  token: string,
): Promise<Whose | null> {
  const league = chosen(storage);
  if (league === null) return null;
  const { platform, leagueId, user } = league;
  const got = await loadTradeLeague(fetch, serverUrl, token, platform, leagueId, user);
  if (got.kind !== "ok") return null;
  const keyOf = (playerId: string, name: string, position: string): string =>
    platform === "sleeper" ? playerId : byName(name, position);
  const mine = new Set<string>();
  const held = new Set<string>();
  for (const team of got.league.teams) {
    for (const player of team.players) {
      const key = keyOf(player.playerId, player.name, player.position ?? "");
      held.add(key);
      if (team.mine) mine.add(key);
    }
  }
  return (player) => {
    const key = keyOf(player.playerId, player.name, player.position);
    if (mine.has(key)) return "yours";
    return held.has(key) ? null : "free";
  };
}
