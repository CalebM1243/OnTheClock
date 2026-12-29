/**
 * What each page's "See also" offers, from `related` in its own `page.json`; written out by
 * the build as the other `page-*-rows.ts`.
 */
import { relatedRows } from "./page-row-lists.mjs";
import { PAGES } from "./page-files";

export const RELATED = relatedRows(PAGES);
