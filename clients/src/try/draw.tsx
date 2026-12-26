/**
 * The try-a-draft page drawn at build time (`scripts/drawn-page-plugin.mjs`): the fixed
 * words only, as the script draws them before the first board. No player is in the HTML.
 */
import { renderToString } from "preact-render-to-string";

import type { Drawing } from "../site/drawn";
import { PAGE_CSS } from "./page-css";
import { TryApp } from "./TryApp";

export function draw(): Drawing {
  const html = renderToString(
    <TryApp
      fetch={() => Promise.reject(new Error("not while building"))}
      probe={() => Promise.resolve(null)}
      reducedMotion={true}
    />,
  );
  // Marked as not started yet: if the page's script is lost, `boot-guard.js` reloads it.
  // The script's first draw takes the mark off.
  return { html: html.replace("<div ", "<div data-boot "), css: PAGE_CSS, data: null };
}
