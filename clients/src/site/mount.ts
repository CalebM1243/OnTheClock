/** Puts a page into its place in the HTML, and takes away what stood there until now: the
 * first screen the build drew (site/first-screen.tsx). A page that fails to draw leaves the
 * first screen standing, with its Reload button. From then on it keeps the person's place on
 * the page for when they come back (place.ts). */
import { render as draw, type ComponentChild } from "preact";

import { keepPlace } from "./place";
import { showPresses } from "./touch";

/** How long the old page takes to leave (scripts/page-fade-plugin.mjs). */
const LEAVING_MS = 50;

/** The old page leaving, in the first half of the fade between pages (#1503). Drawing the app
 * takes away the first screen's bar and logo, which ends the fade where it stands: done after
 * this half, that only shows the new page sooner, and waits no more than 50 ms. */
function leaving(): Animation[] {
  // Not every browser (nor the tests' stand-in) can list them.
  const all = (document as Partial<Document>).getAnimations?.call(document) ?? [];
  return all.filter(
    (animation) =>
      (animation.effect as KeyframeEffect | null)?.pseudoElement === "::view-transition-old(root)",
  );
}

function put(page: ComponentChild, host: HTMLElement): void {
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

/** Draws at once, or, while the old page is still leaving, the moment it has left. */
export function render(page: ComponentChild, host: HTMLElement): void {
  const running = leaving();
  if (running.length === 0) {
    put(page, host);
    return;
  }
  // A page put in the background can stop its animations: it is drawn all the same.
  const late = new Promise((resolve) => setTimeout(resolve, 2 * LEAVING_MS));
  const left = Promise.allSettled(running.map((animation) => animation.finished));
  void Promise.race([left, late]).then(() => put(page, host));
}
