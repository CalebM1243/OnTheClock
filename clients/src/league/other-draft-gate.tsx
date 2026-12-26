/**
 * Loads the notice of another league's draft (OtherDraft.tsx) for someone in two leagues or
 * more. Anyone else, and a connection that loses the script, sees nothing.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { hasSeveral } from "./league-count";
import type { Props } from "./OtherDraft";

let loaded: typeof import("./OtherDraft") | null = null;

export function OtherDraft(props: Props): JSX.Element | null {
  const several = hasSeveral(props.storage);
  const [, setArrived] = useState(false);
  useEffect(() => {
    if (!several || loaded !== null) return;
    void import("./OtherDraft").then(
      (code) => {
        loaded = code;
        setArrived(true);
      },
      () => undefined,
    );
  }, [several]);
  return several && loaded !== null ? <loaded.OtherDraft {...props} /> : null;
}
