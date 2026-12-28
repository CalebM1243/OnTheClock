/** Small words the panel, its team sheet and its side columns share (apart from `common.tsx`,
 * which every page of the site loads for the logo). */
import { percent } from "../core/format";
import type { LikelyView } from "../core/view";
import { createContext, type JSX } from "preact";
import { useContext } from "preact/hooks";

/** A player's position, in its own color. */
export function Pos({ position }: { readonly position: string | null }) {
  return (
    <span class="otc-pos" data-pos={position ?? ""}>
      {position ?? "?"}
    </span>
  );
}

// Set by the extension's build, which shows no pictures and opens no player view.
declare const __OTC_NO_PICTURES__: boolean | undefined;

/** How the website makes a chip's name open the player view. The extension provides none. */
export const LikelyNameContext = createContext<((one: LikelyView) => JSX.Element) | null>(null);

/** Who a team will likely take, the likeliest first. */
export function LikelyChips({ likely }: { readonly likely: readonly LikelyView[] }) {
  const named = typeof __OTC_NO_PICTURES__ === "undefined" ? useContext(LikelyNameContext) : null;
  if (likely.length === 0) return null;
  return (
    <div class="otc-chips" role="group" aria-label="Likeliest picks">
      {likely.map((one) => (
        <span
          class="otc-chip"
          key={one.playerId}
          title={[one.position, one.nflTeam].filter(Boolean).join(" · ")}
        >
          {named === null ? one.name : named(one)} <b class="num">{percent(one.chance)}</b>
        </span>
      ))}
    </div>
  );
}
