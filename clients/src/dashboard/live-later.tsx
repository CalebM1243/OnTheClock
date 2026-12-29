/** The live panel's code (live-part.tsx), asked for as soon as the Draft page is up
 * (boot-app.tsx), so it is here by the time someone follows a draft. A page opened on a draft
 * asks for it with its own code (site/early-start.ts). */
import type { JSX } from "preact";

import { Loading } from "../league/Loading";
import { NoFade } from "../site/NoFade";
import { part } from "../site/later";
import type { LiveDraftProps } from "./live-part";

const live = part(
  "live",
  () => import("./live-part"),
  (code) => code.PANEL_CSS,
  <Loading shape="rows">Opening the draft…</Loading>,
  "panel",
);

export const loadLive = live.load;
export const whenLive = live.whenHere;

/** The followed draft, once its code is here. */
export function LiveDraftLater(props: LiveDraftProps): JSX.Element {
  const it = live.useIt("the draft panel");
  return (
    <>
      <NoFade />
      {it.here !== null ? <it.here.LiveDraft {...props} /> : <div class="ots-frame">{it.wait}</div>}
    </>
  );
}
