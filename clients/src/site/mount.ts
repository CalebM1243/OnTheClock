/** Draws a page into its place in the HTML, and from then on keeps the person's place on it
 * for when they come back (place.ts). */
import { render as draw, type ComponentChild } from "preact";

import { keepPlace } from "./place";
import { showPresses } from "./touch";

export function render(page: ComponentChild, host: HTMLElement): void {
  draw(page, host);
  keepPlace();
  showPresses();
}
