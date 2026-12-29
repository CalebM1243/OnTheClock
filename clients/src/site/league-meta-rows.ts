/** What the app knows about each page under More before its code has loaded. The dashboard and extension
 * builds write this list in place of this file (`scripts/pages.mjs`); tests read the pages'
 * own files here. */
import { metaRows } from "./league-row-lists.mjs";
import { LEAGUE_PAGES } from "./league-page-files";

export const META = metaRows(LEAGUE_PAGES);
