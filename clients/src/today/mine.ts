/** Whose a player is: on your team in one of your leagues, on your list, or somebody's in a
 * league of yours. Read from the rosters Trades reads and from your saved list. */
import type { NewsOut, SpotOut } from "../core/api.gen";
import { bareId } from "../core/player-id";
import { readTags, TAGS_PATH } from "../core/tags";
import { loadMyLeagues, MAX_READ, type MyLeague } from "../league/all-leagues";
import { LOAD_TIMEOUT_MS, request, type LeagueFetch } from "../league/load";
import { loadTradeLeague } from "../league/trade-load";
import { FREE, ownersOf, YOURS, type Owners } from "../teams/owners";

export interface League {
  readonly name: string;
  readonly owners: Owners;
}

export interface Followed {
  readonly leagues: readonly League[];
  /** Sleeper ids on your list. */
  readonly listed: ReadonlySet<string>;
}

export const NOBODY: Followed = { leagues: [], listed: new Set() };

async function leagueOf(
  fetch: LeagueFetch,
  serverUrl: string,
  token: string,
  league: MyLeague,
): Promise<League | null> {
  const got = await loadTradeLeague(
    fetch,
    serverUrl,
    token,
    league.platform,
    league.leagueId,
    league.username,
  );
  return got.kind === "ok"
    ? { name: league.name, owners: ownersOf(got.league, league.platform) }
    : null;
}

async function listOf(
  fetch: LeagueFetch,
  serverUrl: string,
  token: string,
): Promise<ReadonlySet<string>> {
  const got = await request<ReadonlySet<string> | { kind: "problem" }>(
    fetch,
    serverUrl,
    token,
    TAGS_PATH,
    async (answer) => {
      const tags = answer.status === 200 ? readTags(await answer.json()) : null;
      return new Set((tags ?? []).filter((t) => t.tag !== "avoid").map((t) => bareId(t.playerId)));
    },
    LOAD_TIMEOUT_MS,
  );
  return got instanceof Set ? got : new Set();
}

/** Never throws; a league that can't be read is left out. */
export async function loadFollowed(
  fetch: LeagueFetch,
  serverUrl: string,
  token: string,
  username: string | null,
): Promise<Followed> {
  const [found, listed] = await Promise.all([
    loadMyLeagues({ fetch, serverUrl, token }, username),
    listOf(fetch, serverUrl, token),
  ]);
  const open = found.leagues.filter((l) => !l.over && !l.undrafted && l.platform !== "yahoo");
  const read = await Promise.all(
    open.slice(0, MAX_READ).map((l) => leagueOf(fetch, serverUrl, token, l)),
  );
  return { leagues: read.filter((l) => l !== null), listed };
}

export interface Standing {
  /** 0: on your team; 1: on your list; 2: the rest. */
  readonly rank: 0 | 1 | 2;
  /** The leagues he is on your team in. */
  readonly yours: readonly string[];
  /** Somebody has him, or he is one people know. */
  readonly shown: boolean;
}

export function standing(row: NewsOut, followed: Followed): Standing {
  // `ownersOf` asks by the site's own number, or by name where it has none.
  const spot = { playerId: row.playerId, espnId: row.espnId, name: row.name } as SpotOut;
  const owners = followed.leagues.map((l) => ({
    name: l.name,
    owner: l.owners.of(spot, row.position),
  }));
  const yours = owners.filter((o) => o.owner === YOURS).map((o) => o.name);
  const listed = followed.listed.has(row.playerId);
  const taken = owners.some((o) => o.owner !== null && o.owner !== FREE);
  return {
    rank: yours.length > 0 ? 0 : listed ? 1 : 2,
    yours,
    shown: row.known || listed || taken,
  };
}
