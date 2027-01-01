/** The calculator drawn at build time (`scripts/drawn-page-plugin.mjs`): the example week,
 * the table and the text are in the HTML, so it reads without scripts. */
import { renderToString } from "preact-render-to-string";

import type { Drawing } from "../site/drawn";
import { GuillotinePage } from "./GuillotinePage";
import { PAGE_CSS } from "./page-css";

export function draw(): Drawing {
  return { html: renderToString(<GuillotinePage />), css: PAGE_CSS, data: null };
}
