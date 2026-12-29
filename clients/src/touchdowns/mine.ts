/** Whose a listed player is in the chosen Sleeper or ESPN league: yours, free or on
 * waivers, as the server's one answer says it (#2262). Somebody else's, or not known for
 * sure, has no mark. Yahoo leagues are not marked. */
import { useEffect, useState } from "preact/hooks";

import type { PlayerOwner } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import type { KeepersFetch } from "../keepers/ask";
import {
  ESPN_CHOICE_KEY,
  hasPlatform,
  loadChoice,
  loadEspnLeagues,
  loadPlatform,
} from "../league/load";
import { loadOwners, type OwnersOf } from "../site/owners";

export type Marks = ReadonlyMap<string, PlayerOwner>;

const WORDS = { yours: "Yours", free: "Free", waivers: "On waivers", taken: null } as const;

export const markOf = (marks: Marks | null, playerId: string): string | null => {
  const owner = marks?.get(playerId);
  return owner === undefined ? null : WORDS[owner.status];
};

interface Asked {
  readonly fetch: KeepersFetch;
  readonly serverUrl: string;
  readonly token: string;
  readonly storage: TextStore;
}

async function espnLeague({ fetch, serverUrl, token, storage }: Asked): Promise<OwnersOf | null> {
  const listed = await loadEspnLeagues(fetch, serverUrl, token);
  if (listed.kind !== "ok") return null;
  const chosen = storage.getItem(ESPN_CHOICE_KEY);
  const league = listed.leagues.find((l) => l.leagueId === chosen) ?? listed.leagues[0];
  if (league === undefined) return null;
  return { fetch, serverUrl, token, platform: "espn", leagueId: league.leagueId };
}

/** The league the browser is on; with no site ever picked, a Sleeper choice, else ESPN. */
async function leagueOf(asked: Asked): Promise<OwnersOf | null> {
  const platform = loadPlatform(asked.storage);
  if (platform === "espn") return espnLeague(asked);
  if (platform !== "sleeper") return null;
  const choice = loadChoice(asked.storage);
  if (choice === null) return hasPlatform(asked.storage) ? null : espnLeague(asked);
  const { fetch, serverUrl, token } = asked;
  const { leagueId, username: user } = choice;
  return { fetch, serverUrl, token, platform: "sleeper", leagueId, user };
}

/** `null` until read, with no league, or when it can't be read: the table stands without
 * marks. */
export function useMarks(
  fetch: KeepersFetch,
  serverUrl: string,
  token: string,
  storage: TextStore,
  ids: readonly string[],
): Marks | null {
  const [marks, setMarks] = useState<Marks | null>(null);
  const asked = ids.join(",");
  useEffect(() => {
    if (asked === "") return undefined;
    let live = true;
    void leagueOf({ fetch, serverUrl, token, storage }).then(async (league) => {
      const got = league === null ? null : await loadOwners(league, asked.split(","));
      // Nothing known is no marks at all: a page offers no "yours only" over it.
      if (live) setMarks(got === null || got.size === 0 ? null : got);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, storage, asked]);
  return marks;
}
