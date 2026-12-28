/** The person's running backs, each with his backup and who has him. */
import type { HandcuffTeam, TradeLeagueOut, TradePlayerOut } from "../core/api.gen";
import { FREE, nameKey, ownersOf, YOURS, type Owners, type Wanted } from "../core/owners";

export interface Yours {
  /** The person's back. */
  readonly back: string;
  /** His backup; null when he has none to name. */
  readonly backup: string | null;
  /** Who has the backup: "Free", "Yours", a team's name, or null when it can't be said. */
  readonly who: string | null;
  /** Said instead of a backup: the back is one himself, or isn't in the list. */
  readonly note: string | null;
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

function rowOf(
  player: TradePlayerOut,
  teams: readonly HandcuffTeam[],
  owners: Owners,
  platform: string,
): Yours | null {
  const started = clubOf(player, teams, starterOf, platform);
  if (started !== undefined && started.backup !== "") {
    const who = backupOwner(owners, started);
    return { back: player.name, backup: started.backup, who, note: null };
  }
  const listed = teams.filter((t) => t.backup !== "");
  const behind = clubOf(player, listed, backupOf, platform);
  if (behind === undefined) {
    return { back: player.name, backup: null, who: null, note: UNKNOWN_BACKUP };
  }
  // With the man ahead of him on the person's team too, that man's row says it all.
  if (owners.of(starterOf(behind), "RB") === YOURS) return null;
  return { back: player.name, backup: null, who: null, note: startsAhead(behind.starter) };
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
