/** The page drawn at build time (`scripts/drawn-page-plugin.mjs`): the themes and how to
 * change a name are in the HTML, so it reads without scripts. */
import { renderToString } from "preact-render-to-string";

import type { Drawing } from "../site/drawn";
import { PAGE_CSS } from "./page-css";
import { TeamNamesPage } from "./TeamNamesPage";

export function draw(): Drawing {
  return { html: renderToString(<TeamNamesPage />), css: PAGE_CSS, data: null };
}
