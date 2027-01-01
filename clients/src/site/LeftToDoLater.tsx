/** The Draft page's list of what is left, fetched once the page is up. A part that can't load
 * leaves the page without the list, which works without it. */
import { useEffect, useState } from "preact/hooks";

import type { TextStore } from "../dashboard/remembered";
import type { LeftToDo } from "./LeftToDo";

/** The card above waits this long for the list, so that both come at once. */
export const PART_MS = 3_000;

/** The league the list will be about, whose settings may have to be read first. */
export interface ListOf {
  readonly storage: TextStore;
  readonly league: string;
  /** Left out, nothing is asked. */
  readonly token: string | undefined;
}

/** The list's part: `undefined` while it is on its way, `null` when it can't be had. With
 * `of`, it also waits (no longer than for the part) for settings that have to be read. */
export function useLeftToDo(of?: ListOf): typeof LeftToDo | null | undefined {
  const [part, setPart] = useState<{
    readonly List: typeof LeftToDo | null;
    readonly league: string | undefined;
  } | null>(null);
  const asks = of?.token === undefined ? undefined : of.league;
  useEffect(() => {
    let live = true;
    const show = (List: typeof LeftToDo | null): void => {
      clearTimeout(late);
      if (live) setPart({ List, league: asks });
    };
    let late = setTimeout(() => show(null), PART_MS);
    void import("./LeftToDo").then(
      (found) => {
        const reading =
          of?.token === undefined ? null : found.readFirst(of.storage, of.league, of.token);
        if (reading === null) {
          show(found.LeftToDo);
          return;
        }
        // The list is here: a slow read only costs the wait, not the list.
        clearTimeout(late);
        late = setTimeout(() => show(found.LeftToDo), PART_MS);
        void reading.then(() => show(found.LeftToDo));
      },
      () => show(null),
    );
    return () => {
      live = false;
      clearTimeout(late);
    };
  }, [asks]);
  if (part === null) return undefined;
  // Another league's turn to be read: its settings first, as above.
  return asks !== undefined && part.league !== asks ? undefined : part.List;
}
