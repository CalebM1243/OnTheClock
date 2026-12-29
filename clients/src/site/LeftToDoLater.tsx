/** The Draft page's list of what is left, fetched once the page is up. A part that can't load
 * leaves the page without the list, which works without it. */
import { useEffect, useState } from "preact/hooks";

import type { LeftToDo } from "./LeftToDo";

/** The card above waits this long for the list, so that both come at once. */
export const PART_MS = 3_000;

/** The list's part: `undefined` while it is on its way, `null` when it can't be had. */
export function useLeftToDo(): typeof LeftToDo | null | undefined {
  const [part, setPart] = useState<{ readonly List: typeof LeftToDo | null } | null>(null);
  useEffect(() => {
    let live = true;
    const show = (List: typeof LeftToDo | null): void => {
      if (live) setPart({ List });
    };
    const late = setTimeout(() => show(null), PART_MS);
    void import("./LeftToDo").then(
      (found) => {
        clearTimeout(late);
        show(found.LeftToDo);
      },
      () => {
        clearTimeout(late);
        show(null);
      },
    );
    return () => {
      live = false;
      clearTimeout(late);
    };
  }, []);
  return part === null ? undefined : part.List;
}
