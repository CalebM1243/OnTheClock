/** Whose a listed player is in the chosen Sleeper or ESPN league: yours, or free. Yahoo
 * leagues are not marked. */
import { useEffect, useState } from "preact/hooks";

import type { RosteredOut } from "../core/api.gen";
import { ask, unanswered } from "../core/ask";
import type { TextStore } from "../dashboard/remembered";
import { LOAD_TIMEOUT_MS, type KeepersFetch } from "../keepers/load";
import {
  ESPN_CHOICE_KEY,
  hasPlatform,
  loadChoice,
  loadEspnLeagues,
  loadPlatform,
} from "../league/load";
import { loadTradeLeague } from "../league/trade-load";

export interface Rosters {
  readonly mine: ReadonlySet<string>;
  readonly taken: ReadonlySet<string>;
  /** Names on a team that the server has no id for: never called free. */
  readonly unmatched: ReadonlySet<string>;
}

export const markOf = (
  rosters: Rosters | null,
  row: { readonly playerId: string; readonly name: string },
): "Yours" | "Free" | null => {
  if (rosters === null) return null;
  if (rosters.mine.has(row.playerId)) return "Yours";
  return rosters.taken.has(row.playerId) || rosters.unmatched.has(row.name) ? null : "Free";
};

interface Asked {
  readonly fetch: KeepersFetch;
  readonly serverUrl: string;
  readonly token: string;
  readonly storage: TextStore;
}

async function sleeperRosters({
  fetch,
  serverUrl,
  token,
  storage,
}: Asked): Promise<Rosters | null> {
  const choice = loadChoice(storage);
  if (choice === null) return null;
  const { leagueId, username } = choice;
  const got = await loadTradeLeague(fetch, serverUrl, token, "sleeper", leagueId, username);
  if (got.kind !== "ok") return null;
  const ids = (mine: boolean) =>
    new Set(
      got.league.teams
        .filter((t) => !mine || t.mine)
        .flatMap((t) => t.players.map((p) => p.playerId)),
    );
  return { mine: ids(true), taken: ids(false), unmatched: new Set() };
}

async function espnRosters({ fetch, serverUrl, token, storage }: Asked): Promise<Rosters | null> {
  const listed = await loadEspnLeagues(fetch, serverUrl, token);
  if (listed.kind !== "ok") return null;
  const chosen = storage.getItem(ESPN_CHOICE_KEY);
  const league = listed.leagues.find((l) => l.leagueId === chosen) ?? listed.leagues[0];
  if (league === undefined) return null;
  const path = `/api/v1/espn/leagues/${encodeURIComponent(league.leagueId)}/rostered`;
  const result = await ask(
    fetch,
    serverUrl,
    token,
    path,
    {},
    LOAD_TIMEOUT_MS,
    async (answer): Promise<Rosters | null> => {
      if (answer.status !== 200) return null;
      const body = (await answer.json().catch(() => null)) as RosteredOut | null;
      if (body === null || !body.ready || !Array.isArray(body.taken)) return null;
      return {
        mine: new Set(body.mine),
        taken: new Set(body.taken),
        unmatched: new Set(body.unmatched),
      };
    },
  );
  return result === null || unanswered(result) ? null : result;
}

/** The league the browser is on; with no site ever picked, a Sleeper choice, else ESPN. */
async function rostersOf(asked: Asked): Promise<Rosters | null> {
  const platform = loadPlatform(asked.storage);
  if (platform === "espn") return espnRosters(asked);
  if (platform !== "sleeper") return null;
  if (!hasPlatform(asked.storage) && loadChoice(asked.storage) === null) return espnRosters(asked);
  return sleeperRosters(asked);
}

/** `null` with no league, or when it can't be read: the table stands without marks. */
export function useRosters(
  fetch: KeepersFetch,
  serverUrl: string,
  token: string,
  storage: TextStore,
  signedOut: boolean,
): Rosters | null {
  const [rosters, setRosters] = useState<Rosters | null>(null);
  useEffect(() => {
    if (signedOut) return undefined;
    let live = true;
    void rostersOf({ fetch, serverUrl, token, storage }).then((got) => {
      if (live) setRosters(got);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, storage, signedOut]);
  return rosters;
}
