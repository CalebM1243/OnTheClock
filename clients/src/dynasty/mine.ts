/** Which players are the person's own, for the list (#3200). The reading is in its own
 * file, so the page loads it only when there is a list to mark. */
import { useEffect, useState } from "preact/hooks";

import type { TextStore } from "../dashboard/remembered";
import type { DynastyFetch } from "./load";

const NONE: ReadonlySet<string> = new Set();

export function useMine(
  ready: boolean,
  storage: TextStore,
  fetch: DynastyFetch,
  serverUrl: string,
  token: string,
): ReadonlySet<string> {
  const [mine, setMine] = useState(NONE);
  useEffect(() => {
    if (!ready) return;
    let live = true;
    void import("./read-mine")
      .then(({ readMine }) => readMine(storage, fetch, serverUrl, token))
      .then((found) => {
        if (live) setMine(found);
      })
      .catch(() => undefined); // nothing marked, as with no league
    return () => {
      live = false;
    };
  }, [ready, storage, fetch, serverUrl, token]);
  return mine;
}
