/**
 * A page drawn at build time (`scripts/drawn-page-plugin.mjs`): the script takes the
 * drawn markup over, with the data it was drawn from, which the build puts beside it.
 */
import { render, type ComponentChild } from "preact";

export interface Drawing {
  /** The markup inside `<main id="app">`. */
  readonly html: string;
  readonly css: string;
  /** What it was drawn from, for the script to draw the same again. */
  readonly data: unknown;
}

export const DATA_ID = "ot-drawn";

/** The data beside the drawing, or null: a page served without its drawing. */
export function drawnData(): unknown {
  const text = document.getElementById(DATA_ID)?.textContent;
  return text === undefined || text === null ? null : JSON.parse(text);
}

/** Starts a page in `host`. `render`, not `hydrate`: it keeps the drawn elements and
 * also corrects what the build could not know (the chosen colors). The page's styles are
 * in the built HTML already, so the script doesn't carry them a second time. */
export function start(host: Element, page: ComponentChild): void {
  render(page, host);
}
