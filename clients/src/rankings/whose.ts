/**
 * Who has each ranked player in the chosen league, from the league's teams (the Trades
 * page's read). Sleeper's players match by number; ESPN numbers its players its own way, so
 * there a team defense matches by club, and anyone else by name and position. There, two of
 * one name or a missing club leave a player unmarked rather than call him free when he may
 * not be. A read that fails marks nobody.
 */
import type { TextStore } from "../dashboard/remembered";
import { loadChoice, loadPlatform } from "../league/choice";
import { chosenEspnLeague } from "../league/espn-choice";
import { loadListedEspn } from "../league/espn-listed";
import type { LeagueFetch } from "../league/load";
import { loadTradeLeague } from "../league/trade-load";
import { ageWords } from "../outlook/words";

export type Mark = "yours" | "free";
type Site = "sleeper" | "espn";
export type Whose = (player: {
  readonly playerId: string;
  readonly name: string;
  readonly position: string;
  readonly team?: string | null;
}) => Mark | null;

interface Held {
  readonly mine: boolean;
  readonly team: string | null;
}

const SUFFIXES = new Set(["jr", "sr", "ii", "iii", "iv"]);

function byName(name: string, position: string): string {
  const words = name.toLowerCase().split(/\s+/);
  while (words.length > 1 && SUFFIXES.has((words.at(-1) ?? "").replace(/\./g, ""))) words.pop();
  return `${words.join("").replace(/[^a-z0-9]/g, "")}|${position}`;
}

/** A defense is its club: ESPN calls it "ARI D/ST", the rankings "ARI Defense". */
const espnKey = (name: string, position: string, team: string | null): string =>
  position === "DEF" && team !== null ? `${team}|DEF` : byName(name, position);

/** An ESPN league's mark, from everyone on a team who goes by this player's key. */
function espnMark(same: readonly Held[], team: string | null): Mark | null {
  if (same.length === 0) return team === null ? null : "free";
  const his = same.filter((held) => held.team === null || team === null || held.team === team);
  return his.length === 1 && his[0]?.mine === true ? "yours" : null;
}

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

/** Which league the marks are from, and for ESPN how long ago it was read. */
export async function loadWhoseLine(
  storage: TextStore,
  fetch: LeagueFetch,
  serverUrl: string,
  token: string,
): Promise<string | null> {
  const league = chosen(storage);
  if (league === null) return null;
  const { platform, leagueId } = league;
  if (platform === "sleeper") {
    const name = loadChoice(storage)?.name;
    return name === undefined ? null : `Teams from ${name}.`;
  }
  const listed = await loadListedEspn(fetch, serverUrl, token, { shown: leagueId, quick: true });
  const found = listed.kind === "ok" ? listed.leagues.find((l) => l.leagueId === leagueId) : null;
  if (!found) return null;
  const age = found.readAt ? `, as ESPN showed them ${ageWords(found.readAt, Date.now())}` : "";
  return `Teams from ${found.name || "your ESPN league"}${age}.`;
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
  const espn = platform === "espn";
  const held = new Map<string, Held[]>();
  for (const team of got.league.teams) {
    for (const player of team.players) {
      const key = espn ? espnKey(player.name, player.position ?? "", player.team) : player.playerId;
      const same = held.get(key) ?? [];
      held.set(key, [...same, { mine: team.mine, team: player.team ?? null }]);
    }
  }
  return (player) => {
    const club = player.team ?? null;
    if (espn) return espnMark(held.get(espnKey(player.name, player.position, club)) ?? [], club);
    const same = held.get(player.playerId);
    if (same === undefined) return "free";
    return same.some((one) => one.mine) ? "yours" : null;
  };
}
