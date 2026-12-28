/** Whose a listed player is in the chosen Sleeper league: yours, or free. No other site's
 * league is marked: theirs number the players differently. */
import { useEffect, useState } from "preact/hooks";

import type { TextStore } from "../dashboard/remembered";
import type { KeepersFetch } from "../keepers/load";
import { loadChoice } from "../league/load";
import { loadTradeLeague } from "../league/trade-load";

export interface Rosters {
  readonly mine: ReadonlySet<string>;
  readonly taken: ReadonlySet<string>;
}

export const markOf = (rosters: Rosters | null, id: string): "Yours" | "Free" | null => {
  if (rosters === null) return null;
  if (rosters.mine.has(id)) return "Yours";
  return rosters.taken.has(id) ? null : "Free";
};

/** `null` with no Sleeper league chosen, or when it can't be read: the table stands. */
export function useRosters(
  fetch: KeepersFetch,
  serverUrl: string,
  token: string,
  storage: TextStore,
  signedOut: boolean,
): Rosters | null {
  const [rosters, setRosters] = useState<Rosters | null>(null);
  useEffect(() => {
    const choice = loadChoice(storage);
    if (choice === null || signedOut) return undefined;
    let live = true;
    void loadTradeLeague(fetch, serverUrl, token, "sleeper", choice.leagueId, choice.username).then(
      (got) => {
        if (!live || got.kind !== "ok") return;
        const ids = (mine: boolean) =>
          new Set(
            got.league.teams
              .filter((t) => !mine || t.mine)
              .flatMap((t) => t.players.map((p) => p.playerId)),
          );
        setRosters({ mine: ids(true), taken: ids(false) });
      },
    );
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, storage, signedOut]);
  return rosters;
}
