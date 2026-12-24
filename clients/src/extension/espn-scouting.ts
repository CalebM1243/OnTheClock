/**
 * The ESPN half of the scouting report (docs/SCOUTING.md): on an ESPN league page, read
 * the league's finished drafts (this season's once it is drafted, and up to three
 * earlier ones) with the page's own login, the same way the draft room reads them for
 * the pick predictions (`espn-capture.ts`), plus each team's name and owner key. The
 * owner key is a hash made here (`ownerKey`): ESPN account ids never leave the page.
 * Read-only on ESPN.
 */
import {
  draftedIds,
  leagueUrl,
  ownerKeys,
  pastPlayersFilter,
  pastPlayersUrl,
  pastSeasonForServer,
  pastSeasons,
  type Digest,
} from "../core/espn";
import { teamNames } from "../core/espn-history";
import { draftedOf, type LeaguePage } from "../core/espn-waivers";

export interface ScoutingSnapshot {
  readonly season: number;
  readonly teams: readonly { id: number; name: string; ownerKey: string }[];
  readonly seasons: readonly Record<string, unknown>[];
  /** ESPN's `draftDetail.drafted` (null when it doesn't say): a league that hasn't drafted
   * is kept for weeks on the server (issue #997). */
  readonly drafted: boolean | null;
}

/** Reads one ESPN URL with the page's login; null when it can't. */
export type ReadJson = (url: string, headers: Record<string, string>) => Promise<unknown>;

function drafted(league: unknown): boolean {
  const detail = (league as { draftDetail?: { drafted?: unknown } } | null)?.draftDetail;
  return detail?.drafted === true;
}

/** The snapshot for the server, or a problem in words. Never throws. */
export async function readScouting(
  page: LeaguePage,
  read: ReadJson,
  digest: Digest,
): Promise<{ snapshot: ScoutingSnapshot } | { problem: string }> {
  try {
    const room = { leagueId: page.leagueId, season: String(page.season), teamId: null };
    const current = await read(leagueUrl(room), {});
    if (current === null) return { problem: "couldn't read the league from ESPN" };
    const keys = await ownerKeys(current, page.leagueId, digest);
    const names = new Map(teamNames(current).map((team) => [team.id, team.name]));
    const teams = [...keys].map(([id, ownerKey]) => ({
      id,
      name: names.get(id) ?? `Team ${id}`,
      ownerKey,
    }));
    if (teams.length === 0) return { problem: "no team of this league has an owner" };
    const one = async (season: string, known: unknown): Promise<Record<string, unknown> | null> => {
      const league = known ?? (await read(leagueUrl({ ...room, season }), {}));
      const ids = draftedIds(league);
      if (league === null || ids.length === 0) return null;
      const players =
        (await read(pastPlayersUrl(season), { "X-Fantasy-Filter": pastPlayersFilter(ids) })) ?? [];
      const seasonKeys = await ownerKeys(league, page.leagueId, digest);
      return pastSeasonForServer(season, league, players, seasonKeys);
    };
    const reads = pastSeasons(current, room.season).map((season) => one(season, null));
    if (drafted(current)) reads.unshift(one(room.season, current));
    const seasons = (await Promise.all(reads)).filter(
      (season): season is Record<string, unknown> => season !== null,
    );
    return { snapshot: { season: page.season, teams, seasons, drafted: draftedOf(current) } };
  } catch {
    return { problem: "couldn't read the league's past drafts" };
  }
}
