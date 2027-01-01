/** Whom a leaguemate took first in each past season: the facts beside the habits. */
import type { JSX } from "preact";

import type { FirstPick, LeaguemateReport } from "../core/api.gen";
import { ordinal } from "../core/ordinal";
import { Tap } from "../player/Tap";
import { PlayerPic } from "../ui/PlayerPic";

/** A kept answer from before this field has none. */
export const firstPicksOf = (mate: LeaguemateReport): readonly FirstPick[] =>
  (mate as Partial<LeaguemateReport>).pastFirsts ?? [];

/** The picks by season, in the order sent (newest season first). */
function bySeason(picks: readonly FirstPick[]): readonly (readonly [string, FirstPick[]])[] {
  const seasons = new Map<string, FirstPick[]>();
  for (const pick of picks) {
    seasons.set(pick.season, [...(seasons.get(pick.season) ?? []), pick]);
  }
  return [...seasons];
}

export function FirstPicks({ mate }: { readonly mate: LeaguemateReport }): JSX.Element | null {
  const picks = firstPicksOf(mate);
  if (picks.length === 0) return null;
  return (
    <div class="osc-took">
      <h3>First picks</h3>
      {bySeason(picks).map(([season, taken]) => (
        <section key={season} aria-label={`${mate.teamName}, ${season}`}>
          <h4>{season}</h4>
          <ul>
            {taken.map((pick) => (
              <li key={pick.pickNo} class="ot-taps">
                <Tap
                  player={{ ...pick, team: null }}
                  pic={<PlayerPic source="sleeper" player={{ ...pick, team: null }} size="s" />}
                />
                <span class="osc-took-name">
                  {pick.name}
                  {pick.position !== null && <small> {pick.position}</small>}
                </span>
                <span class="osc-took-at">
                  {pick.price === null ? `${ordinal(pick.pickNo)} pick` : `$${pick.price}`}
                </span>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}
