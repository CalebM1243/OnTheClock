/** Small words the panel, its team sheet and its side columns share (apart from `common.tsx`,
 * which every page of the site loads for the logo). */
import { percent } from "../core/format";
import type { LikelyView } from "../core/view";

/** A player's position, in its own color. */
export function Pos({ position }: { readonly position: string | null }) {
  return (
    <span class="otc-pos" data-pos={position ?? ""}>
      {position ?? "?"}
    </span>
  );
}

/** Who a team will likely take, the likeliest first. */
export function LikelyChips({ likely }: { readonly likely: readonly LikelyView[] }) {
  if (likely.length === 0) return null;
  return (
    <div class="otc-chips" role="group" aria-label="Likeliest picks">
      {likely.map((one) => (
        <span
          class="otc-chip"
          key={one.playerId}
          title={[one.position, one.nflTeam].filter(Boolean).join(" · ")}
        >
          {one.name} <b class="num">{percent(one.chance)}</b>
        </span>
      ))}
    </div>
  );
}
