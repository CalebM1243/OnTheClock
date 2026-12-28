/**
 * The menu and the footer, from what the pages say about themselves (`dashboard/<page>/page.json`). The
 * dashboard and extension builds write these rows in place of this file
 * (`scripts/pages.mjs`); tests and the other builds read the files here. One module each,
 * so a page carries only the list it reads.
 */
import { footerRows, menuRows } from "./page-row-lists.mjs";
import { PAGES } from "./page-files";

export const MENU = menuRows(PAGES);
export const FOOTER = footerRows(PAGES);
