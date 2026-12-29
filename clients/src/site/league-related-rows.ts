/** What "See also" offers at the foot of each League page, from `related` in its own file. The
 * builds write this list in place of this file (`scripts/pages.mjs`). */
import { relatedRows } from "./league-row-lists.mjs";
import { LEAGUE_PAGES } from "./league-page-files";

export const LEAGUE_RELATED = relatedRows(LEAGUE_PAGES);
