/** The starters of the league chosen on the League page, for the games they play in. */
import { useEffect, useState } from "preact/hooks";

import type { LineupPlayerOut } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import { chosenLeague, ESPN_CHOICE_KEY, loadPlatform } from "../league/choice";
import { loadLineup } from "../league/lineup-load";
import type { LeagueFetch } from "../league/load";
import { wasSignedIn } from "../site/signed-in-note";

/** Empty while no league is chosen or its answer isn't here: the games stand without. */
export function useStarters(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  storage: TextStore,
  week: number | null,
): readonly LineupPlayerOut[] {
  const [mine, setMine] = useState<readonly LineupPlayerOut[]>([]);
  useEffect(() => {
    const platform = loadPlatform(storage);
    const choice = chosenLeague(storage, platform);
    const id = platform === "espn" ? storage.getItem(ESPN_CHOICE_KEY) : choice?.leagueId;
    if (week === null || !id || (token === "" && !wasSignedIn(storage))) return undefined;
    let live = true;
    void loadLineup(fetchFn, baseUrl, token, platform, id, choice?.username ?? null).then(
      (answer) => {
        // Another week's players belong to other games.
        if (!live || answer.kind !== "ok" || answer.lineup.week !== week) return;
        const seats = answer.lineup.setSeats ?? answer.lineup.best;
        setMine(seats.flatMap((seat) => (seat.player === null ? [] : [seat.player])));
      },
    );
    return () => {
      live = false;
    };
  }, [token, week]);
  return mine;
}
