/** The read that keeps a saved Sleeper or Yahoo league up to date, loaded only for one, so
 * the Prep pages are no heavier for everyone else. */
import type { ComponentType, JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { PartProps } from "./LeagueBar";

export function RereadLater(props: PartProps): JSX.Element | null {
  const [Read, setRead] = useState<ComponentType<PartProps> | null>(null);
  // The league the page opened with: one picked later was just read.
  const [wanted] = useState(
    () => props.setup.source.kind === "sleeper" || props.setup.source.kind === "yahoo",
  );
  useEffect(() => {
    if (!wanted) return;
    void import("./Reread").then(
      (found) => setRead(() => found.Reread),
      () => undefined, // a chunk that can't load: the league stays as it was last read
    );
  }, []);
  return Read === null ? null : <Read {...props} />;
}
