/** "Share my lineup" at the foot of the lineup's table (issue #2009). Only this button is
 * in the page; the sheet and the card come when it is tapped. */
import type { JSX } from "preact";

import type { LineupOut } from "../core/api.gen";
import { ShareButton } from "./ShareButton";

export function ShareLineup({ lineup }: { readonly lineup: LineupOut }): JSX.Element {
  return (
    <ShareButton
      label="Share my lineup"
      load={() => import("./sheets").then((m) => m.LineupSheet)}
      sheet={{ lineup }}
    />
  );
}
