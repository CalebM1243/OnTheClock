/** The rows of the More list. The dashboard and extension
 * builds write this list in place of this file (`scripts/pages.mjs`); tests read the pages'
 * own files here. */
import { listRows } from "./league-row-lists.mjs";
import { LEAGUE_PAGES } from "./league-page-files";

export const LIST = listRows(LEAGUE_PAGES);
