/** The pages beside League with a tile under its More, from `more` in their own `page.json`;
 * written out by the build as the other `page-*-rows.ts`. */
import { moreRows } from "./page-row-lists.mjs";
import { PAGES } from "./page-files";

export const BESIDE = moreRows(PAGES);
