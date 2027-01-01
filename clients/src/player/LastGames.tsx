/** His last games as small bars: on the card at the mouse and in an opened row. */
import type { JSX } from "preact";

import type { PeekFacts } from "./peek-read";

export function LastGames({ last }: { readonly last: PeekFacts["last"] }): JSX.Element | null {
  if (last.length === 0) return null;
  const top = Math.max(1, ...last.map((g) => g.points));
  return (
    <div class="ot-peek-games">
      {last.map((g) => (
        <span key={g.week}>
          <small>{g.points.toFixed(1)}</small>
          <i style={{ height: `${Math.max(2, (Math.max(0, g.points) / top) * 30)}px` }} />
          <small>Wk {g.week}</small>
        </span>
      ))}
    </div>
  );
}
