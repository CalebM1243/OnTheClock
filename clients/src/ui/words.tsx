/** Small words the panel, its team sheet and its side columns share (apart from `common.tsx`,
 * which every page of the site loads for the logo). */
import { percent, shortName } from "../core/format";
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
function shown(one: LikelyView, short: boolean): string {
  return short ? shortName(one.name, one.position) : one.name;
}

export function LikelyChips({
  likely,
  short = false,
}: {
  readonly likely: readonly LikelyView[];
  /** "J. Gibbs" where room is tight. The pages that draw names their own way keep theirs. */
  readonly short?: boolean;
}) {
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
          {named === null ? shown(one, short) : named(one)} <b class="num">{percent(one.chance)}</b>
        </span>
      ))}
    </div>
  );
}
