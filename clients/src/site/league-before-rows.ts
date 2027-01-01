/** What each page will show once a week has been played. The dashboard and extension
 * builds write this list in place of this file (`scripts/pages.mjs`); tests read the pages'
 * own files here. */
import { beforeRows } from "./league-row-lists.mjs";
import { LEAGUE_PAGES } from "./league-page-files";

export const WILL_SHOW = beforeRows(LEAGUE_PAGES);
