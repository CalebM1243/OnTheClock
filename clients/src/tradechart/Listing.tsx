/** The chart itself: a column for each position on a wide screen, one list with a filter
 * on a narrow one. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { ChartPlayer } from "../core/api.gen";
import { POSITIONS } from "./load";
import { Rows, type RowProps } from "./Rows";

const WIDE = "(min-width: 900px)";
const FILTERS = ["All", ...POSITIONS] as const;

function useWide(): boolean {
  const asks = typeof matchMedia === "function";
  const [wide, setWide] = useState(() => asks && matchMedia(WIDE).matches);
  useEffect(() => {
    if (!asks) return undefined;
    const media = matchMedia(WIDE);
    const changed = (): void => setWide(media.matches);
    media.addEventListener("change", changed);
    return () => media.removeEventListener("change", changed);
  }, [asks]);
  return wide;
}

export function Listing(props: {
  readonly players: readonly ChartPlayer[];
  readonly rows: RowProps;
}): JSX.Element {
  const { players, rows } = props;
  const wide = useWide();
  const [shown, setShown] = useState<(typeof FILTERS)[number]>("All");
  const of = (position: string): ChartPlayer[] => players.filter((p) => p.position === position);
  if (wide) {
    return (
      <div class="ottb-columns">
        {POSITIONS.map((position) => (
          <section key={position} class="ots-card" aria-label={position}>
            <h2>{position}</h2>
            <Rows {...rows} players={of(position)} />
          </section>
        ))}
      </div>
    );
  }
  return (
    <section class="ots-card" aria-label="The chart">
      <div class="ot-seg ottb-filters" role="group" aria-label="Position">
        {FILTERS.map((f) => (
          <button key={f} type="button" aria-pressed={shown === f} onClick={() => setShown(f)}>
            {f}
          </button>
        ))}
      </div>
      <Rows {...rows} players={shown === "All" ? players : of(shown)} />
    </section>
  );
}
