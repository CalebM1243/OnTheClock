/** Who the sheet's league keeps, read once the sheet is on the screen. */
import { createContext } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { TextStore } from "../dashboard/remembered";
import type { BoardFetch } from "../board/load";
import type { LeagueFetch } from "../league/load";
import { mineFor } from "../site/keepers-mine";
import { keepersOf, type SheetKeepers } from "./kept";

export const KeepersContext = createContext<SheetKeepers | null>(null);

export interface KeeperSource {
  readonly site: "sleeper" | "espn";
  readonly id: string;
}

export interface KeepersAt {
  readonly serverUrl: string;
  readonly token: string;
  readonly fetch: BoardFetch & LeagueFetch;
  readonly storage: TextStore;
}

/** `null` while it is read, on a failed read and for a league that keeps nobody. */
export function useKeepers(at: KeepersAt, source: KeeperSource | null): SheetKeepers | null {
  const { serverUrl, token, fetch, storage } = at;
  const key = source === null ? null : `${source.site}:${source.id}`;
  const [found, setFound] = useState<{ key: string; keepers: SheetKeepers | null } | null>(null);
  useEffect(() => {
    if (source === null || key === null) return undefined;
    let live = true;
    const tell = (keepers: SheetKeepers | null): void => {
      if (live) setFound({ key, keepers });
    };
    // Loaded apart: the page stays in its size.
    void import("../board/keeping-read")
      .then((code) =>
        source.site === "espn"
          ? code.espnKeeping(fetch, serverUrl, token, source.id)
          : code.sleeperKeeping(fetch, serverUrl, token, source.id, storage, () => live),
      )
      .then(
        (read) => tell(keepersOf(read, mineFor(key))),
        () => tell(null),
      );
    return () => {
      live = false;
    };
  }, [key, serverUrl, token, fetch, storage]);
  return found !== null && found.key === key ? found.keepers : null;
}
