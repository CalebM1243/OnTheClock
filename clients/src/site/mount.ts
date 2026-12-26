/** Puts a page into its place in the HTML, and takes away what stood there until now: the
 * first screen the build drew (site/first-screen.tsx). A page that fails to draw leaves the
 * first screen standing, with its Reload button. From then on it keeps the person's place on
 * the page for when they come back (place.ts). */
import { render as draw, type ComponentChild } from "preact";

import { keepPlace } from "./place";
import { showPresses } from "./touch";

export function render(page: ComponentChild, host: HTMLElement): void {
  const first = host.querySelector(":scope > [data-boot]");
  try {
    draw(page, host);
    first?.remove();
  } catch (error) {
    if (first !== null) host.replaceChildren(first);
    throw error;
  }
  keepPlace();
  showPresses();
}
