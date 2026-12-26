/**
 * The game that leads the Week recap: the two scores as large as on This week, yours first,
 * and under each the starter who brought his team most. `LEAD_CSS` is part of that page's
 * own styles (story.styles.ts).
 */
import type { JSX } from "preact";
import { Tap } from "../player/Tap";

import type { StoryPlayerLineOut } from "../core/api.gen";
import { TeamDisc } from "../site/TeamDisc";
import { WIDE_FROM } from "../site/wide";
import { pts } from "./pts";

export interface LeadSide {
  readonly team: number;
  readonly name: string;
  /** Said in place of the name ("You"); the disc keeps the name's letters. */
  readonly shown?: string | undefined;
  readonly points: string;
  /** The best first. */
  readonly starters: readonly StoryPlayerLineOut[];
}

export function LeadScore(props: {
  readonly sides: readonly LeadSide[];
  /** The number of the team that won; null for a tie. */
  readonly winner: number | null;
  readonly mine: number | null;
}): JSX.Element {
  const { sides, winner, mine } = props;
  return (
    <div class="otw-score">
      {sides.map((side) => (
        <div key={side.team} class="otw-side" data-lost={winner !== null && winner !== side.team}>
          <TeamDisc team={side.team} name={side.name} mine={side.team === mine} size="m" />
          <span class="otl-team-name">{side.shown ?? side.name}</span>{" "}
          <span class="otw-pts">{side.points}</span>
        </div>
      ))}
    </div>
  );
}

/** Who brought each side most in this week; nothing when a side has nobody who scored. */
export function BestStarters({
  sides,
}: {
  readonly sides: readonly LeadSide[];
}): JSX.Element | null {
  const best = sides.map((side) => side.starters[0]);
  if (best.some((man) => man === undefined || man.points <= 0)) return null;
  return (
    <ul class="otw-best">
      {best.map(
        (man, i) =>
          man !== undefined && (
            <li key={sides[i]?.team} class="ot-taps">
              <Tap player={pictured(man)} />
              <span class="otw-man">
                <strong>{man.name}</strong>{" "}
                <span class="otl-team-sub">{pts(man.points)} points</span>
              </span>
            </li>
          ),
      )}
    </ul>
  );
}

/** A player of the recap as his picture wants him; an older server sends no id. */
export function pictured(man: {
  readonly name: string;
  readonly position?: string | null;
  readonly playerId?: string | null | undefined;
  readonly nflTeam?: string | null | undefined;
}): { playerId: string; name: string; position: string | null; team: string | null } {
  return {
    playerId: man.playerId ?? "",
    name: man.name,
    // A defense's id on Sleeper is its team's letters; an award doesn't say its position.
    position: man.position ?? (/^[A-Z]{2,3}$/.test(man.playerId ?? "") ? "DEF" : null),
    team: man.nflTeam ?? null,
  };
}

export const LEAD_CSS = `
.otw-lead { container-type: inline-size; }
.otw-score, .otw-best { display: grid; grid-template-columns: 1fr 1fr; column-gap: var(--ot-space-3); min-width: 0; }
.otw-side { display: grid; grid-template-columns: auto minmax(0, 1fr); grid-template-rows: 1fr auto; align-items: center; gap: var(--ot-space-3) var(--ot-space-2); min-width: 0; }
.otw-side .otl-team-name { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden; white-space: normal; overflow-wrap: anywhere; text-wrap: balance; line-height: 1.2; }
.otw-pts { grid-column: 1 / -1; font-family: var(--ot-font-head); font-size: min(var(--ot-text-big), 18vw); font-weight: 700; line-height: .9; font-variant-numeric: tabular-nums; }
.otw-side[data-lost="true"] :is(.otw-pts, .otl-team-name) { color: var(--ot-muted); }
.otw-best { list-style: none; margin: 0; padding: var(--ot-space-3) 0 0; border-top: 1px solid var(--ot-line); }
.otw-best > li { display: flex; align-items: center; min-width: 0; }
.otw-man { min-width: 0; line-height: 1.25; overflow-wrap: anywhere; }
.otw-man strong { display: block; font-size: var(--ot-text-sm); }
/* The right side mirrors the left, so the two scores stand at the card's edges. */
.otw-side:last-child { grid-template-columns: minmax(0, 1fr) auto; text-align: right; justify-items: end; }
.otw-side:last-child .ots-team { grid-area: 1 / 2; }
.otw-side:last-child .otl-team-name { grid-area: 1 / 1; }
.otw-best > li:last-child { flex-direction: row-reverse; text-align: right; }
.otw-best > li:last-child .op-lead { margin: 0 0 0 10px; }
/* Large text on a phone: the name under the disc, and the two starters under each other. */
@container (max-width: 12em) {
  .otw-side, .otw-side:last-child { grid-template-columns: minmax(0, 1fr); }
  .otw-side:last-child :is(.ots-team, .otl-team-name) { grid-area: auto; }
  .otw-side .otl-team-name { -webkit-line-clamp: 3; }
  .otw-best { grid-template-columns: minmax(0, 1fr); row-gap: var(--ot-space-3); }
}
@media (max-width: 379px) { .otw-pts { font-size: min(var(--ot-text-display), 18vw); } }
@media (max-width: 339px) { .otw-pts { font-size: min(var(--ot-text-title), 15vw); } }
@media ${WIDE_FROM} { .otw-pts { font-size: min(var(--ot-text-giant), 20cqi); } .otw-side .otl-team-name { font-size: var(--ot-text-md); } }
`;
