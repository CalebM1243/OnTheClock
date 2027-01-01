/** Who has whom in the person's saved league; `null` while it is read, or without one. */
import { useEffect, useState } from "preact/hooks";

import type { TextStore } from "../dashboard/remembered";
import type { LeagueFetch } from "../league/load";
import { loadTradeLeague } from "../league/trade-load";
import { loadSetupWithLeague } from "../site/league-link";
import { ownersOf, type Owner } from "./owners";

export type OwnerOf = (player: {
  readonly playerId: string;
  readonly espnId: number | null;
  readonly name: string;
}) => Owner;

export function useOwners(
  props: {
    readonly serverUrl: string;
    readonly storage: TextStore;
    readonly fetch: LeagueFetch;
  },
  token: string,
): OwnerOf | null {
  const [owners, setOwners] = useState<OwnerOf | null>(null);
  useEffect(() => {
    let live = true;
    const { source } = loadSetupWithLeague(props.storage);
    setOwners(null);
    if (source.kind !== "sleeper" && source.kind !== "espn") return undefined;
    const user =
      source.kind === "sleeper" ? props.storage.getItem("ontheclock.league.sleeperUser") : null;
    void loadTradeLeague(props.fetch, props.serverUrl, token, source.kind, source.id, user).then(
      (loaded) => {
        // A league that can't be read costs only the owners' names.
        if (live && loaded.kind === "ok")
          setOwners(() => ownersOf(loaded.league, source.kind === "espn"));
      },
    );
    return () => {
      live = false;
    };
  }, [props.serverUrl, token]);
  return owners;
}
