/** The pages' names in the line that says one could not load. The dashboard and extension
 * builds write this list in place of this file (`scripts/pages.mjs`); tests read the pages'
 * own files here. */
import { whatRows } from "./league-row-lists.mjs";
import { LEAGUE_PAGES } from "./league-page-files";

export const WHAT = whatRows(LEAGUE_PAGES);
