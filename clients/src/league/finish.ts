/** How a finished league ended (issue #1320): the champion and your finish, from the
 * playoff-odds answer. Nothing before the final is over, and nothing where there is no
 * bracket (a guillotine league). */
import { useEffect, useState } from "preact/hooks";

import type { BracketTeamOut, PlayoffOdds } from "../core/api.gen";
import type { LeagueFetch, Platform } from "./load";
import { teamLabel } from "./names";
import { roundText } from "./oddsChart";
import { loadPlayoffOdds } from "./oddsLoad";

export interface Finish {
  readonly champion: { readonly team: number; readonly name: string };
  /** Your team, when the page knows which it is. */
  readonly mine: { readonly team: number; readonly state: MyState } | null;
}

/** "Champion", "Out in the semifinals", "Missed the playoffs". */
export type MyState = string;

function stateOf(row: BracketTeamOut): MyState {
  if (row.state === "champion") return "Champion";
  return row.outRound === null ? "Missed the playoffs" : `Out in ${roundText(row.outRound)}`;
}

export function finishOf(odds: PlayoffOdds): Finish | null {
  const teams = odds.bracket?.teams ?? [];
  const winner = teams.find((t) => t.state === "champion");
  if (winner === undefined) return null;
  const own = teams.find((t) => t.team === odds.mine);
  return {
    champion: { team: winner.team, name: teamLabel(odds.teamNames, winner.team) },
    mine: own === undefined ? null : { team: own.team, state: stateOf(own) },
  };
}

/** The first line of the season-over card. */
export function finishLine(finish: Finish): string | null {
  const state = finish.mine?.state;
  if (state === undefined) return null;
  if (state === "Champion") return "You won the title";
  return `You finished: ${state.charAt(0).toLowerCase()}${state.slice(1)}`;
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
