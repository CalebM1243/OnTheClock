/** Small words the panel, its team sheet and its side columns share (apart from `common.tsx`,
 * which every page of the site loads for the logo). */
import { percent } from "../core/format";
import { draftName } from "../core/short-name";
import type { LikelyView, OpponentRow } from "../core/view";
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
export const LikelyNameContext = createContext<
  ((one: LikelyView, words?: string) => JSX.Element) | null
>(null);

/** A likely pick's name as `words`, opening his view where the website says how. */
export function LikelyName(props: { readonly one: LikelyView; readonly words: string }) {
  const named = typeof __OTC_NO_PICTURES__ === "undefined" ? useContext(LikelyNameContext) : null;
  return named === null ? <>{props.words}</> : named(props.one, props.words);
}

/** What a team has drafted, position by position. */
export function Roster({ row }: { readonly row: OpponentRow }) {
  return (
    <span class="otc-opp-roster num">
      {row.counts.length === 0
        ? "No picks yet"
        : row.counts.map(({ position, count }) => (
            <span class="otc-opp-count" key={position} data-none={count === 0 ? "true" : "false"}>
              <Pos position={position} /> {count}
            </span>
          ))}
    </span>
  );
}

/** Who a team will likely take, the likeliest first. */
function shown(one: LikelyView, short: boolean): string {
  return short ? draftName(one.name, one.position) : one.name;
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
