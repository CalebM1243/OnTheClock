/** The person's running backs, each with his backup and who has him. */
import type { HandcuffTeam, TradeLeagueOut, TradePlayerOut } from "../core/api.gen";
import { FREE, nameKey, ownersOf, type Owners, type Wanted } from "../core/owners";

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

/** Whether the rostered player is this man of the list. */
function same(player: TradePlayerOut, man: Wanted, platform: string): boolean {
  const id = platform === "espn" ? man.espnId?.toString() : man.playerId;
  return player.playerId === id || nameKey(player.name) === nameKey(man.name);
}

function rowOf(
  player: TradePlayerOut,
  teams: readonly HandcuffTeam[],
  owners: Owners,
  platform: string,
): Yours | null {
  const started = teams.find((t) =>
    same(player, wanted(t.starter, t.starterId, t.starterSleeperId), platform),
  );
  if (started !== undefined && started.backup !== "") {
    const who = backupOwner(owners, started);
    return { back: player.name, backup: started.backup, who, note: null };
  }
  const behind = teams.find(
    (t) =>
      t.backup !== "" && same(player, wanted(t.backup, t.backupId, t.backupSleeperId), platform),
  );
  if (behind === undefined) {
    return { back: player.name, backup: null, who: null, note: UNKNOWN_BACKUP };
  }
  // With the man ahead of him on the person's team too, that man's row says it all.
  const ahead = wanted(behind.starter, behind.starterId, behind.starterSleeperId);
  if (owners.of(ahead, "RB") === "Yours") return null;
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
