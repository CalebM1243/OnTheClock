/**
 * A league's head-to-head games for the Rivalries tab, as the extension reads them from
 * ESPN with the person's login (`POST /api/v1/espn/leagues/{league}/rivalries`,
 * docs/RIVALRIES.md): this season's and up to {@link MAX_RIVALRY_PAST} earlier ones.
 *
 * This season comes from the league views the reader already has (teams, owners,
 * settings) and the schedule the report card's history reads (`?view=mStandings`). An
 * earlier season is read with `?view=mStandings&view=mTeam&view=mSettings`: the schedule
 * with each side's `totalPoints`, the teams and their owners, and
 * `scheduleSettings.matchupPeriodCount` (the regular season; playoff games are left
 * out). A past season's teams are renumbered to this season's by the team's owner,
 * matched here in the page: owner ids never leave it. A game with a team whose owner
 * is not in the league now is left out and counted.
 */
import { parseGames, type HistoryGame } from "./espn-history";
import { READS, type LeaguePage } from "./espn-waivers";

export const MAX_RIVALRY_PAST = 5;
const OWNER = /^\{[0-9A-F-]{36}\}$/;

export interface RivalrySeason {
  readonly season: number;
  readonly games: HistoryGame[];
}

export interface RivalrySnapshot {
  readonly teams: number[];
  readonly myTeam: number | null;
  readonly seasons: RivalrySeason[];
  readonly leftOut: number;
}

type Json = Record<string, unknown>;

function obj(value: unknown): Json {
  return typeof value === "object" && value !== null ? (value as Json) : {};
}
function list(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}
function int(value: unknown): number | null {
  return typeof value === "number" && Number.isInteger(value) ? value : null;
}

export function seasonGamesUrl(page: LeaguePage, season: number): string {
  return (
    `${READS}/${season}/segments/0/leagues/${page.leagueId}` +
    "?view=mStandings&view=mTeam&view=mSettings"
  );
}

/** Team number -> its owner's ESPN id (upper case), for teams that have one. */
export function teamOwners(league: unknown): Map<number, string> {
  const out = new Map<number, string>();
  for (const raw of list(obj(league).teams).slice(0, 64)) {
    const team = obj(raw);
    const id = int(team.id);
    const owner = typeof team.primaryOwner === "string" ? team.primaryOwner : list(team.owners)[0];
    if (id === null || typeof owner !== "string") continue;
    const upper = owner.trim().toUpperCase();
    if (OWNER.test(upper)) out.set(id, upper);
  }
  return out;
}

/** The earlier seasons ESPN lists for the league, newest first. */
export function rivalryPastSeasons(league: unknown, season: number): number[] {
  const listed = list(obj(obj(league).status).previousSeasons);
  const years = listed.filter(
    (y): y is number => typeof y === "number" && Number.isInteger(y) && y >= 2000 && y < season,
  );
  return [...new Set(years)].sort((a, b) => b - a).slice(0, MAX_RIVALRY_PAST);
}

/** One season's regular-season games with its teams renumbered to this season's
 * (`teamOf`: that season's team -> this season's). Returns them and how many games
 * were left out for a team with no current number. */
export function regularGames(
  payload: unknown,
  teamOf: ReadonlyMap<number, number>,
): { games: HistoryGame[]; leftOut: number } {
  const regular = int(obj(obj(obj(payload).settings).scheduleSettings).matchupPeriodCount);
  const games: HistoryGame[] = [];
  let leftOut = 0;
  for (const game of parseGames(payload)) {
    if (regular !== null && regular >= 1 && game.week > regular) continue;
    const home = teamOf.get(game.home);
    const away = teamOf.get(game.away);
    if (home === undefined || away === undefined) {
      leftOut += 1;
      continue;
    }
    games.push({ ...game, home, away });
  }
  return { games, leftOut };
}

/** A past season's team -> this season's team, by owner. */
export function renumbering(
  past: unknown,
  currentOwners: ReadonlyMap<number, string>,
): Map<number, number> {
  const byOwner = new Map<string, number>();
  for (const [team, owner] of currentOwners) byOwner.set(owner, team);
  const out = new Map<number, number>();
  for (const [team, owner] of teamOwners(past)) {
    const now = byOwner.get(owner);
    if (now !== undefined) out.set(team, now);
  }
  return out;
}

/** The snapshot from this season's payload and the earlier seasons' (`null` where a
 * read failed). `null` when this season has no team. */
export function rivalrySnapshot(
  season: number,
  current: unknown,
  past: readonly { season: number; payload: unknown }[],
  myTeam: number | null,
): RivalrySnapshot | null {
  const owners = teamOwners(current);
  const teams = list(obj(current).teams)
    .map((t) => int(obj(t).id))
    .filter((id): id is number => id !== null && id >= 0 && id <= 1000)
    .slice(0, 32);
  if (teams.length === 0) return null;
  const same = new Map(teams.map((id) => [id, id]));
  const seasons: RivalrySeason[] = [{ season, games: regularGames(current, same).games }];
  let leftOut = 0;
  for (const one of past) {
    if (one.payload === null) continue;
    const made = regularGames(one.payload, renumbering(one.payload, owners));
    seasons.push({ season: one.season, games: made.games });
    leftOut += made.leftOut;
  }
  return {
    teams,
    myTeam: myTeam !== null && teams.includes(myTeam) ? myTeam : null,
    seasons,
    leftOut,
  };
}
