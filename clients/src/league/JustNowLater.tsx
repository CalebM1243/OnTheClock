/** "Just now" (JustNow.tsx) while a game is on; its script is fetched only then. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { LineupOut } from "../core/api.gen";
import type { JustNowProps } from "./JustNow";
import { stageOf } from "./matchup-words";

type Code = typeof import("./JustNow");

export function JustNowLater(
  props: Omit<JustNowProps, "lineup"> & { readonly lineup: LineupOut | null },
): JSX.Element | null {
  const { lineup } = props;
  const on = lineup !== null && lineup.opponent !== null && stageOf(lineup) === "live";
  const [code, setCode] = useState<Code | null>(null);
  useEffect(() => {
    if (!on || code !== null) return undefined;
    let live = true;
    // Without the script there is no list, and the page is as it was.
    import("./JustNow").then(
      (page) => live && setCode(page),
      () => undefined,
    );
    return () => {
      live = false;
    };
  }, [on, code]);
  return on && code !== null ? <code.JustNow {...props} lineup={lineup} /> : null;
}
