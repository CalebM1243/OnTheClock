/** Where a Yahoo league's data is from: on its own, for the pages that need nothing more. */
import type { JSX } from "preact";

import { platformLink } from "./platform-link";

/** The first line of the footer on a Yahoo league's pages: where the data is from. Yahoo
 * asks for it, so its words and link stay as they are. */
export function YahooSource({ leagueId }: { readonly leagueId: string }): JSX.Element {
  return (
    <a
      class="otl-yahoo-from"
      href={platformLink("yahoo", leagueId) ?? "https://football.fantasysports.yahoo.com/"}
      target="_blank"
      rel="noopener noreferrer"
    >
      Fantasy data provided by Yahoo Fantasy
    </a>
  );
}
