/** The person's running backs, each with his backup and who has him. */
import type { HandcuffTeam, TradeLeagueOut, TradePlayerOut } from "../core/api.gen";
import { FREE, nameKey, ownersOf, YOURS, type Owners, type Wanted } from "../core/owners";
import type { TapPlayer } from "../player/Tap";

export interface Yours {
  /** The person's back. */
  readonly back: string;
  /** His backup; null when he has none to name. */
  readonly backup: string | null;
  /** Who has the backup: "Free", "Yours", a team's name, or null when it can't be said. */
  readonly who: string | null;
  /** Said instead of a backup: the back is one himself, or isn't in the list. */
  readonly note: string | null;
  /** The back, with his id in the league. */
  readonly man: TapPlayer;
  /** Whom the second line names: the backup, or the man ahead of him. His id is the one
   * of the league's own site, and "" (plain text) where the list has none. */
  readonly other: TapPlayer | null;
}

export const UNKNOWN_BACKUP = "We don't know his backup";
export const startsAhead = (starter: string): string => `${starter} starts ahead of him.`;

/** The number of an `espn:<number>`. */
function espnNumber(siteId: string | null): number | null {
  const found = /^espn:(\d{1,12})$/.exec(siteId ?? "");
  return found === null ? null : Number(found[1]);
}

function wanted(name: string, siteId: string | null, sleeperId: string | null): Wanted {
  return { name, playerId: sleeperId, espnId: espnNumber(siteId) };
}

/** Who has this club's backup. */
export function backupOwner(owners: Owners, team: HandcuffTeam): string | null {
  if (team.backup === "") return null;
  return owners.of(wanted(team.backup, team.backupId, team.backupSleeperId), "RB");
}

/** The club whose starter or backup is this rostered player: by id first, and only then
 * by name, so two men with one name can't be taken for each other. */
function clubOf(
  player: TradePlayerOut,
  teams: readonly HandcuffTeam[],
  man: (team: HandcuffTeam) => Wanted,
  platform: string,
): HandcuffTeam | undefined {
  const id = (t: HandcuffTeam) =>
    platform === "espn" ? man(t).espnId?.toString() : man(t).playerId;
  return (
    teams.find((t) => id(t) === player.playerId) ??
    teams.find((t) => nameKey(man(t).name) === nameKey(player.name))
  );
}

const starterOf = (t: HandcuffTeam): Wanted => wanted(t.starter, t.starterId, t.starterSleeperId);
const backupOf = (t: HandcuffTeam): Wanted => wanted(t.backup, t.backupId, t.backupSleeperId);

/** A man of the list, as the league's own site knows him. */
function listed(
  team: HandcuffTeam,
  man: (team: HandcuffTeam) => Wanted,
  platform: string,
): TapPlayer {
  const { name, playerId, espnId } = man(team);
  const ids: Record<string, string | null | undefined> = {
    sleeper: playerId,
    espn: espnId?.toString(),
  };
  const club = team.logo.toUpperCase();
  return { name, playerId: ids[platform] ?? "", position: "RB", team: club };
}

function rowOf(
  player: TradePlayerOut,
  teams: readonly HandcuffTeam[],
  owners: Owners,
  platform: string,
): Yours | null {
  const back = player.name;
  const { playerId, team, injury } = player;
  const man: TapPlayer = { name: back, playerId, position: "RB", team, injury };
  const started = clubOf(player, teams, starterOf, platform);
  if (started !== undefined && started.backup !== "") {
    const who = backupOwner(owners, started);
    const other = listed(started, backupOf, platform);
    return { back, backup: started.backup, who, note: null, man, other };
  }
  const known = teams.filter((t) => t.backup !== "");
  const behind = clubOf(player, known, backupOf, platform);
  if (behind === undefined) {
    return { back, backup: null, who: null, note: UNKNOWN_BACKUP, man, other: null };
  }
  // With the man ahead of him on the person's team too, that man's row says it all.
  if (owners.of(starterOf(behind), "RB") === YOURS) return null;
  const other = listed(behind, starterOf, platform);
  return { back, backup: null, who: null, note: startsAhead(behind.starter), man, other };
}

/** Free backups first, then the taken ones, then the backs with no backup to name. */
function rank(row: Yours): number {
  if (row.note !== null) return 2;
  return row.who === FREE ? 0 : 1;
}

export function yourBacks(
  league: TradeLeagueOut,
  platform: string,
  teams: readonly HandcuffTeam[],
): readonly Yours[] {
  const owners = ownersOf(league, platform);
  const mine = league.teams.find((team) => team.mine)?.players ?? [];
  return mine
    .filter((player) => player.position === "RB")
    .map((player) => rowOf(player, teams, owners, platform))
    .filter((row) => row !== null)
    .sort((a, b) => rank(a) - rank(b));
}
