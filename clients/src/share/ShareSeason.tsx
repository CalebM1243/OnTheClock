/** The share button of the Season recap (issue #1932). Like ShareWeek.tsx, only this is in
 * the page: the sheet and the card are fetched at the first press. */
import type { JSX } from "preact";

import type { SeasonResult } from "../league/season-result";
import { ShareButton } from "./ShareButton";

export function ShareSeason({ result }: { readonly result: SeasonResult }): JSX.Element {
  return (
    <ShareButton
      label="Share my season"
      load={() => import("./sheets").then((m) => m.SeasonSheet)}
      sheet={{ result }}
    />
  );
}
