/** The pages a problem report may name. The dashboard and extension
 * builds write this list in place of this file (`scripts/pages.mjs`); tests read the pages'
 * own files here. */
import { nameRows } from "./league-row-lists.mjs";
import { LEAGUE_PAGES } from "./league-page-files";

export const NAMES = nameRows(LEAGUE_PAGES);
