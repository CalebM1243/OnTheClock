/**
 * What Everything lists of the pages beside League, from what they say about themselves
 * (`dashboard/<page>/page.json`); written out by the build as the other `page-*-rows.ts`.
 */
import { everythingRows } from "./page-row-lists.mjs";
import { PAGES } from "./page-files";

export const EVERYTHING = everythingRows(PAGES);
