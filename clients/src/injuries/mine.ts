/** Who is on the person's own roster, in the league chosen on the League page. */
import { useEffect, useState } from "preact/hooks";

import type { TextStore } from "../dashboard/remembered";
import { loadChoice, type LeagueFetch } from "../league/load";
import { loadTradeLeague } from "../league/trade-load";
import { loadSetupWithLeague } from "../site/league-link";
import { playerKey } from "./words";

/** `null` while there is no league or its rosters aren't to be had: the report stands
 * without. `undefined` while they are being read. */
export function useRoster(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  storage: TextStore,
): ReadonlySet<string> | null | undefined {
  const [{ source }] = useState(() => loadSetupWithLeague(storage));
  // A typed-in ESPN setup has no league to read.
  const [mine, setMine] = useState<ReadonlySet<string> | null | undefined>(
    source.kind === "typed" ? null : undefined,
  );
  useEffect(() => {
    // No key is the usual sign-in: the browser's cookie answers for it.
    if (source.kind === "typed") return undefined;
    let live = true;
    const choice = loadChoice(storage);
    const username = choice?.leagueId === source.id ? choice.username : null;
    void loadTradeLeague(fetchFn, baseUrl, token, source.kind, source.id, username).then((read) => {
      if (!live) return;
      const team = read.kind === "ok" ? read.league.teams.find((one) => one.mine) : undefined;
      if (team === undefined) {
        setMine(null);
        return;
      }
      setMine(new Set(team.players.map((p) => playerKey(p.name, p.team))));
    });
    return () => {
      live = false;
    };
  }, [token]);
  return mine;
}
