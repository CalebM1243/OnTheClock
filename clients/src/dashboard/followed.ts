/** The league a followed draft belongs to (#1573). */
import { useEffect, useState } from "preact/hooks";

import type { DraftState, DraftStore } from "../core/state";

/** The Sleeper league of the board on the page, if it is `draftId`'s board. */
export function useBoardLeague(store: DraftStore, draftId: string | null): string | null {
  const [board, setBoard] = useState(() => contextOf(store.state));
  useEffect(() => {
    setBoard(contextOf(store.state));
    return store.subscribe((state) => setBoard(contextOf(state)));
  }, [store]);
  if (board === null || board.draftId !== draftId || board.platform !== "sleeper") return null;
  return board.leagueId;
}

const contextOf = (state: DraftState) => state.live?.snapshot.context ?? null;
