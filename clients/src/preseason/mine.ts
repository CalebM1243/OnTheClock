/** The person's own list from the Board, in its saved order: the stars and the tags. */
import { useEffect, useState } from "preact/hooks";

import { fetchPlacedTags } from "../core/list-order";
import { LIST_TAGS } from "../core/my-list";
import { bareId } from "../core/player-id";
import type { LeagueFetch } from "../league/load";

/** Sleeper ids, first place first; none until read, and none if the read fails. */
export function useListed(fetchFn: LeagueFetch, baseUrl: string, token: string): readonly string[] {
  const [listed, setListed] = useState<readonly string[]>([]);
  useEffect(() => {
    let live = true;
    void fetchPlacedTags(fetchFn, baseUrl, token).then((read) => {
      if (!live || read === null) return;
      const on = read.filter((one) => one.tag !== null && LIST_TAGS.includes(one.tag));
      on.sort((a, b) => (a.place ?? read.length) - (b.place ?? read.length));
      setListed(on.map((one) => bareId(one.playerId)));
    });
    return () => {
      live = false;
    };
  }, [fetchFn, baseUrl, token]);
  return listed;
}
