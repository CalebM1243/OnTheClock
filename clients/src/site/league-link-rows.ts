/** The pages an address may open. The dashboard and extension
 * builds write this list in place of this file (`scripts/pages.mjs`); tests read the pages'
 * own files here. */
import { linkRows } from "./league-row-lists.mjs";
import { LEAGUE_PAGES } from "./league-page-files";

export const LINKED = linkRows(LEAGUE_PAGES);
