/** The person's notes for the draft on the page, as lines by team: read once for its league. */
import { useEffect, useMemo, useState } from "preact/hooks";

import type { DraftStore } from "../core/state";
import { mateLeague, type MateServer } from "./load";
import { useMates } from "./use-mates";
import { saidWords } from "./words";

const leagueOf = (store: DraftStore): string | null => {
  const context = store.state.live?.snapshot.context;
  return context === undefined ? null : mateLeague(context.platform, context.leagueId);
};

export function useSaid(server: MateServer, store: DraftStore): ReadonlyMap<string, string> {
  const [league, setLeague] = useState(() => leagueOf(store));
  useEffect(() => {
    // Between two channels there is no board for a moment: the league is still the same.
    const read = (): void => {
      if (store.state.live) setLeague(leagueOf(store));
    };
    read();
    return store.subscribe(read);
  }, [store]);
  const { notes } = useMates(server, league);
  return useMemo(
    () => new Map([...(notes ?? [])].map(([team, note]) => [team, saidWords(note)])),
    [notes],
  );
}
