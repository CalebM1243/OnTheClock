import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { isStranger, peekHash } from "../dashboard/front/stranger";
import { browserStore } from "../site/browser-store";

type Part = typeof import("../site/LookFirst");

/** The box for a look at one's own league without an account (issue #3217), fetched only
 * where it is drawn. Its place is kept while it is on its way, so nothing under it jumps. */
function Later(): JSX.Element | null {
  const [part, setPart] = useState<Part | null | undefined>();
  useEffect(() => {
    void import("../site/LookFirst").then(setPart, () => setPart(null));
  }, []);
  if (part === null) return null; // Its code didn't arrive: the sample league is still there.
  if (part === undefined)
    return <div style="order: 2; height: 127px; margin-top: var(--ot-space-4)" />;
  return (
    <>
      <style>{part.LOOK_CSS}</style>
      <part.LookFirst />
    </>
  );
}

/** Not for someone the front page would send on to the Draft page: it can't be shown there. */
export function LookLater(): JSX.Element | null {
  return isStranger(browserStore(), "", peekHash("someone")) ? <Later /> : null;
}
