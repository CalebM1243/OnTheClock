/** What site search lists under More. The dashboard and extension
 * builds write this list in place of this file (`scripts/pages.mjs`); tests read the pages'
 * own files here. */
import { searchRows } from "./league-row-lists.mjs";
import { LEAGUE_PAGES } from "./league-page-files";

export const LEAGUE_SEARCH = searchRows(LEAGUE_PAGES);
