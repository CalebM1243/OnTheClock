/** The way back at the top of a page beside League (issue #2265): to the page of ours the
 * person came from, otherwise to League. The installed iPhone app has no back button. It
 * stands beside the title, so a title sits at the same height with it and without. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { Icon } from "./Icon";

/** Whether going back in the history leads to another of our pages. */
export function cameFromOurs(
  referrer: string,
  here: { readonly origin: string; readonly pathname: string },
  steps: number,
): boolean {
  if (steps < 2 || referrer === "") return false;
  try {
    const from = new URL(referrer);
    return (
      from.origin === here.origin &&
      from.pathname.startsWith("/app/") &&
      from.pathname !== here.pathname
    );
  } catch {
    return false;
  }
}

/** At the end of a link from the Season recap: its page leads back there, not to League. In
 * the address, because our pages are told of no page before them (`no-referrer`). */
export const FROM_RECAP = "#from-recap";

export function PageBack(): JSX.Element {
  // Read once: a link within the page changes the address.
  const [recap] = useState(() => typeof location !== "undefined" && location.hash === FROM_RECAP);
  if (recap) {
    return (
      <p class="ots-back">
        <a href="/app/league/#recap" aria-label="Back to Season recap">
          <Icon name="chevron-left" />
        </a>
      </p>
    );
  }
  return <BackToLeague />;
}

function BackToLeague(): JSX.Element {
  // The build draws the first screen with no document: "League" there.
  const ours =
    typeof document !== "undefined" && cameFromOurs(document.referrer, location, history.length);
  const back = (event: MouseEvent): void => {
    // A new tab or window is still asked of the link.
    if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey) return;
    event.preventDefault();
    history.back();
  };
  return (
    <p class="ots-back">
      <a
        href="/app/league/"
        aria-label={ours ? "Back" : "Back to League"}
        onClick={ours ? back : undefined}
      >
        <Icon name="chevron-left" />
      </a>
    </p>
  );
}
