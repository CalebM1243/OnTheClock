/** "Road to the draft" (#2706) where a page wants it: its code is fetched only in the months
 * the road runs, and a script that doesn't arrive just leaves the card out. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { RoadToDraft } from "./RoadToDraft";

export function LaterRoad(props: {
  readonly now: number;
  /** False where the page has something better to say about the draft. */
  readonly wanted: boolean;
}): JSX.Element | null {
  const [found, setFound] = useState<typeof RoadToDraft | null>(null);
  const month = new Date(props.now).getUTCMonth();
  const inRoad = month >= 1 && month <= 7 && props.wanted;
  useEffect(() => {
    if (!inRoad) return;
    let live = true;
    void import("./RoadToDraft").then(
      (part) => live && setFound(() => part.RoadToDraft),
      () => undefined,
    );
    return () => {
      live = false;
    };
  }, [inRoad]);
  const Found = found;
  return Found === null || !inRoad ? null : <Found now={props.now} />;
}
