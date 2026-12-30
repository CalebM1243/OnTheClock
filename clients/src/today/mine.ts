/** Whose a player is: on your team in one of your leagues, on your list, or somebody's in a
 * league of yours. Read from the rosters Trades reads and from your saved list. */
import type { NewsOut, SpotOut, TradeLeagueOut } from "../core/api.gen";
import { bareId } from "../core/player-id";
import { readTags, TAGS_PATH } from "../core/tags";
import { loadMyLeagues, MAX_READ, type MyLeague } from "../league/all-leagues";
import { LOAD_TIMEOUT_MS, request, type LeagueFetch } from "../league/load";
import { loadTradeLeague } from "../league/trade-load";
import type { Asked } from "./headlines";
import { FREE, ownersOf, YOURS, type Owners } from "../teams/owners";

export interface League {
  readonly name: string;
  readonly owners: Owners;
  /** Its season is over and no new draft has been held: the rosters are last season's. */
  readonly last?: true;
  /** Your players there, by the site's own numbers. */
  readonly mine?: Asked;
}

export interface Followed {
  readonly leagues: readonly League[];
  /** Sleeper ids on your list. */
  readonly listed: ReadonlySet<string>;
}

export const NOBODY: Followed = { leagues: [], listed: new Set() };

const idsOf = (league: TradeLeagueOut): readonly string[] =>
  league.teams.filter((t) => t.mine).flatMap((t) => t.players.map((p) => p.playerId));

async function leagueOf(
  fetch: LeagueFetch,
  serverUrl: string,
  token: string,
  league: MyLeague,
): Promise<League | null> {
  const last = league.over;
  const got = await loadTradeLeague(
    fetch,
    serverUrl,
    token,
    league.platform,
    league.leagueId,
    league.username,
    undefined,
    last,
  );
  return got.kind === "ok"
    ? {
        name: league.name,
        owners: ownersOf(got.league, league.platform),
        ...(last ? { last } : {}),
        ...(league.platform === "yahoo"
          ? {}
          : { mine: { platform: league.platform, ids: idsOf(got.league) } }),
      }
    : null;
}

/** The leagues whose rosters say who is whose: those being played, then the finished ones
 * whose new draft is still to come (#3046). */
function counted(all: readonly MyLeague[]): readonly MyLeague[] {
  const known = all.filter((l) => l.platform !== "yahoo");
  const drafted = (old: MyLeague): boolean =>
    old.platform === "sleeper" &&
    known.some((l) => l.platform === "sleeper" && l.renewedFrom === old.leagueId && !l.undrafted);
  return [
    ...known.filter((l) => !l.over && !l.undrafted),
    ...known.filter((l) => l.over && !drafted(l)),
  ].slice(0, MAX_READ);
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
  const read = await Promise.all(
    counted(found.leagues).map((l) => leagueOf(fetch, serverUrl, token, l)),
  );
  return { leagues: read.filter((l) => l !== null), listed };
}

export interface Standing {
  /** 0: on your team; 1: on your list; 2: the rest. */
  readonly rank: 0 | 1 | 2;
  /** The leagues he is on your team in. */
  readonly yours: readonly string[];
  /** He was in no team of yours now, but was in these when their season ended. */
  readonly yoursLast?: readonly string[];
  /** Somebody has him, or he is one people know. */
  readonly shown: boolean;
}

/** Whom `standing` can place: a row of news, or a player a headline names. */
export type Placed = Pick<NewsOut, "playerId" | "espnId" | "name" | "position" | "known">;

export function standing(row: Placed, followed: Followed): Standing {
  // `ownersOf` asks by the site's own number, or by name where it has none.
  const spot = { playerId: row.playerId, espnId: row.espnId, name: row.name } as SpotOut;
  const owners = followed.leagues.map((l) => ({
    name: l.name,
    last: l.last === true,
    owner: l.owners.of(spot, row.position),
  }));
  const mine = owners.filter((o) => o.owner === YOURS);
  const yours = mine.filter((o) => !o.last).map((o) => o.name);
  const yoursLast = yours.length > 0 ? [] : mine.map((o) => o.name);
  const listed = followed.listed.has(row.playerId);
  const taken = owners.some((o) => o.owner !== null && o.owner !== FREE);
  return {
    rank: mine.length > 0 ? 0 : listed ? 1 : 2,
    yours,
    ...(yoursLast.length > 0 ? { yoursLast } : {}),
    shown: row.known || listed || taken,
  };
}
