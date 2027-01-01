/** The answer at the top: whom to start, and by how much. */
import type { JSX } from "preact";

import type { StartOut } from "./load";
import { verdict } from "./words";

export function Answer({ out }: { readonly out: StartOut }): JSX.Element | null {
  if (out.week === null) {
    return (
      <section class="ots-card">
        <p role="status">{out.message}</p>
      </section>
    );
  }
  if (out.players.length < 2) return null;
  const said = verdict(out.players);
  return (
    <section class="ots-card ot-start-answer" role="status">
      <h2>{said.headline}</h2>
      {said.detail !== "" && <p>{said.detail}</p>}
      <p class="otl-note">Expected points for week {out.week}. A projection, not a promise.</p>
    </section>
  );
}
