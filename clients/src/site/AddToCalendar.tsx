/** "Add to calendar" beside a draft's date. Not there where the file can't be handed
 * over. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { DraftEvent } from "./calendar-file";

type Adding = typeof import("./calendar-add");

export function AddToCalendar(
  props: Pick<DraftEvent, "name" | "league" | "startMs">,
): JSX.Element | null {
  // Read before the tap: a share sheet opens only straight from one.
  const [code, setCode] = useState<Adding | null>(null);
  useEffect(() => {
    let live = true;
    void import("./calendar-add").then((read) => {
      if (live) setCode(read);
    });
    return () => {
      live = false;
    };
  }, []);
  if (code !== null && !code.canAdd(props)) return null;
  return (
    <p class="ot-calendar">
      <button type="button" class="ot-btn" onClick={() => code?.add(props)}>
        Add to calendar
      </button>
      <span>If the date changes, add it again.</span>
    </p>
  );
}
