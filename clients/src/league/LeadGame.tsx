/**
 * The game that leads the Week recap: the two scores as large as on This week, yours first,
 * and under each the starter who brought his team most. `LEAD_CSS` (lead.styles.ts) is part of that page's
 * own styles (story.styles.ts).
 */
import type { JSX } from "preact";
import { Tap } from "../player/Tap";

import type { StoryPlayerLineOut } from "../core/api.gen";
import { pts } from "./pts";
import { TeamTap } from "./TeamTap";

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
        <div
          key={side.team}
          class="otw-side ot-taps"
          data-lost={winner !== null && winner !== side.team}
        >
          <TeamTap team={side.team} name={side.name} mine={side.team === mine} size="m" />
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
