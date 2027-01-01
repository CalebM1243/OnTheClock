/** The league row's new-season offer, loaded only when it could be wanted (a Sleeper
 * league, between seasons), so the Prep pages are no heavier for it. */
import type { ComponentType, JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { NewSeasonRowProps } from "./NewSeasonRow";

export function NewSeasonLater(props: NewSeasonRowProps): JSX.Element | null {
  const [Row, setRow] = useState<ComponentType<NewSeasonRowProps> | null>(null);
  // From September the league being played is this year's: nothing is fetched then.
  const wanted = props.setup.source.kind === "sleeper" && new Date().getMonth() < 8;
  useEffect(() => {
    if (!wanted) return;
    void import("./NewSeasonRow").then(
      (found) => setRow(() => found.NewSeasonRow),
      () => undefined, // a chunk that can't load: no offer, the row works without it
    );
  }, [wanted]);
  return wanted && Row !== null ? <Row {...props} /> : null;
}
