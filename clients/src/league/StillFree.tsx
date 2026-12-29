/** The free players' list, read for the spot nobody on the bench fits while the week's games
 * are on (still-free.ts says who to name, fix-row.tsx draws them). */
import { useEffect, useState } from "preact/hooks";

import type { FreePlayersAnswer } from "../core/api.gen";
import type { Asking } from "./find-player";
import { keptFree, loadFreeKept } from "./free-load";
import { slotPosition } from "./still-free";

export function useFreeAt(asking: Asking | undefined, slot: string): FreePlayersAnswer | null {
  const position = asking === undefined ? undefined : slotPosition(slot);
  const [read, setRead] = useState(() =>
    asking === undefined || position === undefined ? null : keptFree(asking, position),
  );
  const { serverUrl, token, platform, leagueId, username } = asking ?? {};
  useEffect(() => {
    if (asking === undefined || position === undefined) return undefined;
    let live = true;
    void loadFreeKept(asking, position).then((found) => {
      if (live) setRead(found);
    });
    return () => {
      live = false;
    };
  }, [position, serverUrl, token, platform, leagueId, username]);
  return read?.kind === "ok" ? read.answer : null;
}
