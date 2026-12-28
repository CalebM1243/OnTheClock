/** Who is on the person's own roster, in the league chosen on the League page. */
import { useEffect, useState } from "preact/hooks";

import { loadRemembered, type TextStore } from "../dashboard/remembered";
import { loadChoice, type LeagueFetch } from "../league/load";
import { loadTradeLeague } from "../league/trade-load";
import { loadSetupWithLeague } from "../site/league-link";
import { playerKey } from "./words";

/** `null` while there is no league or its rosters aren't here: the report stands without. */
export function useRoster(
  fetchFn: LeagueFetch,
  baseUrl: string,
  storage: TextStore,
): ReadonlySet<string> | null {
  const [token] = useState(() => loadRemembered(storage).token);
  const [{ source }] = useState(() => loadSetupWithLeague(storage));
  const [mine, setMine] = useState<ReadonlySet<string> | null>(null);
  useEffect(() => {
    if (token === "" || source.kind === "typed") return undefined;
    let live = true;
    const choice = loadChoice(storage);
    const username = choice?.leagueId === source.id ? choice.username : null;
    void loadTradeLeague(fetchFn, baseUrl, token, source.kind, source.id, username).then((read) => {
      if (!live || read.kind !== "ok") return;
      const team = read.league.teams.find((one) => one.mine);
      if (team === undefined) return;
      setMine(new Set(team.players.map((p) => playerKey(p.name, p.team))));
    });
    return () => {
      live = false;
    };
  }, [token]);
  return mine;
}
