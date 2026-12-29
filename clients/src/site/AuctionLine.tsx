/** One line for an auction league on a page about snake drafts (#3003). */
import type { JSX } from "preact";

import type { TextStore } from "../dashboard/remembered";

/** Whether the saved league drafts by auction. Read by itself: the whole of `loadSetup` would
 * weigh more than these pages do. */
function auctionSaved(storage: TextStore): boolean {
  try {
    const saved = JSON.parse(storage.getItem("ontheclock.setup.v1") ?? "null") as unknown;
    return (saved as { auction?: unknown } | null)?.auction === true;
  } catch {
    return false;
  }
}

export function AuctionLine({ storage }: { readonly storage: TextStore }): JSX.Element | null {
  if (!auctionSaved(storage)) return null;
  return (
    <p class="ots-card">
      Your league drafts by auction, so this is about other leagues.{" "}
      <a href="/app/board/">See your prices on the Board</a>
    </p>
  );
}
