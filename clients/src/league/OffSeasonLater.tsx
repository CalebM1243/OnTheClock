/** The off-season page, fetched only for a league whose season is over: the weekly
 * pages keep their weight all season (`npm run check:weight`). */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { Loading } from "./Loading";
import type { OffSeasonProps } from "./OffSeason";

type Page = typeof import("./OffSeason");
let kept: Page | null = null;

export function OffSeasonLater(props: OffSeasonProps): JSX.Element {
  const [code, setCode] = useState<Page | null>(kept);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    // It can arrive after the waiting line is drawn and before this runs: draw again, for
    // nothing else may.
    if (kept !== null) {
      setCode(kept);
      return undefined;
    }
    let live = true;
    import("./OffSeason").then(
      (page) => {
        kept = page;
        if (live) setCode(page);
      },
      () => live && setFailed(true),
    );
    return () => {
      live = false;
    };
  }, []);
  if (code !== null) return <code.OffSeason {...props} />;
  // The sentence alone still says what is going on.
  if (failed) return <p class="ots-status">{props.message}</p>;
  return <Loading>Reading your season…</Loading>;
}
