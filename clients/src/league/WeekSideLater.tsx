/** The cards under the starters (WeekSide.tsx). Only a page with two columns shows them, so
 * their script is fetched only there, after the page is drawn. */
import type { JSX } from "preact";
import { useContext, useEffect, useState } from "preact/hooks";

import { OnlyPages } from "./limit";
import type { WeekSideProps } from "./WeekSide";

type Code = typeof import("./WeekSide");

export function WeekSideLater(props: WeekSideProps): JSX.Element | null {
  // The sample league answers only its own pages' questions: no cards there.
  const whole = useContext(OnlyPages) === null;
  const [code, setCode] = useState<Code | null>(null);
  useEffect(() => {
    if (!whole) return undefined;
    let live = true;
    // Without the script the column ends at the starters.
    import("./WeekSide").then(
      (page) => live && setCode(page),
      () => undefined,
    );
    return () => {
      live = false;
    };
  }, [whole]);
  return whole && code !== null ? <code.WeekSide {...props} /> : null;
}
