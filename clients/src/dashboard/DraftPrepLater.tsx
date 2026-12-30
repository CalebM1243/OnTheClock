/** {@link DraftPrep}, fetched once the card above it is drawn. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { DraftPrepProps } from "./DraftPrep";

export function DraftPrepLater(props: DraftPrepProps): JSX.Element | null {
  const [part, setPart] = useState<(typeof import("./DraftPrep"))["DraftPrep"] | null>(null);
  useEffect(() => {
    // It adds to the page: without it, the card and the list are all there.
    import("./DraftPrep").then(
      (module) => setPart(() => module.DraftPrep),
      () => undefined,
    );
  }, []);
  const Part = part;
  return Part === null ? null : <Part {...props} />;
}
