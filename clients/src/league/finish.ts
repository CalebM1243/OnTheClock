/** How a finished league ended (issue #1320): the champion and your finish, from the
 * playoff-odds answer. A guillotine league has no bracket and so no finish here. Nothing
 * before the league is decided. */
import { useEffect, useState } from "preact/hooks";

import type { PlayoffOdds } from "../core/api.gen";
import type { LeagueFetch, Platform } from "./load";
import { teamLabel } from "./names";
import { championOf, endOf, type Champion } from "./off-season-facts";
import { loadPlayoffOdds } from "./oddsLoad";

export interface MyFinish {
  readonly team: number;
  readonly name: string;
  readonly state: string;
}

export interface Finish {
  readonly champion: Champion;
  /** Your team and how it ended ("Out in the semifinals"), when the page knows which it is. */
  readonly mine: MyFinish | null;
}

export function finishOf(odds: PlayoffOdds): Finish | null {
  const champion = championOf(odds);
  if (champion === null) return null;
  const { mine } = odds;
  const state = mine === null || mine === undefined ? null : endOf(odds, mine);
  if (mine === null || mine === undefined || state === null) return { champion, mine: null };
  const name = teamLabel(odds.teamNames, mine);
  return { champion, mine: { team: mine, name, state } };
}

export interface FinishRead {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string | null;
  readonly username: string;
}

/** The finish once it has been read; `null` while it is on the way and when there is none. */
export function useFinish(read: FinishRead): Finish | null {
  const { serverUrl, fetch, token, platform, leagueId, username } = read;
  const [finish, setFinish] = useState<Finish | null>(null);
  useEffect(() => {
    setFinish(null);
    if (leagueId === null) return undefined;
    let live = true;
    const league = { platform, leagueId, username };
    void loadPlayoffOdds(fetch, serverUrl, token, league).then((result) => {
      if (live && result.kind === "ok") setFinish(finishOf(result.odds));
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, username]);
  return finish;
}
