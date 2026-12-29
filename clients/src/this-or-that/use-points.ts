/** Each shown player's points a game in the last season he played, asked for once. */
import { useEffect, useRef, useState } from "preact/hooks";

import type { EarlierSeasons } from "../core/api.gen";
import { loadSeasons, type PastPlace } from "../player/EarlierSeasons";

function words(past: EarlierSeasons): string {
  if (past.firstSeason) return "Rookie";
  const last = past.seasons[0];
  return last === undefined ? "" : `${last.perGame.toFixed(1)} points a game in ${last.year}`;
}

/** By player id; a player still being read, or with nothing to say, has no words. */
export function usePoints(place: PastPlace, ids: readonly string[]): ReadonlyMap<string, string> {
  const [found, setFound] = useState<ReadonlyMap<string, string>>(new Map());
  const asked = useRef(new Set<string>());
  useEffect(() => {
    for (const id of ids) {
      if (asked.current.has(id)) continue;
      asked.current.add(id);
      void loadSeasons(place, id.replace(/^sleeper:/, "")).then((past) => {
        if ("problem" in past) asked.current.delete(id);
        else setFound((old) => new Map(old).set(id, words(past)));
      });
    }
  }, [ids.join(" ")]);
  return found;
}
