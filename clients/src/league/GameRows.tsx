/** A game as a scoreboard, for the League pages that list games (Week recap, Rivalries). */
import type { JSX } from "preact";

import { TeamDisc } from "../site/TeamDisc";

/** Goes into the styles of each page that shows games. */
export const GAME_CSS = `.otl-game { flex: 1 1 0; min-width: 0; display: flex; flex-direction: column; gap: var(--ot-space-2); }
.otl-gameside { display: flex; align-items: center; gap: var(--ot-space-2); min-width: 0; }
.otl-gameside .otl-team-name { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; flex: 1 1 0; min-width: 0; overflow: hidden; overflow-wrap: anywhere; text-wrap: balance; line-height: 1.2; }
.otl-gameside[data-lead="true"] { gap: var(--ot-space-3); }
.otl-gameside[data-lead="true"] .otl-fig-num { font-size: var(--ot-text-xl); }
.otl-gameside[data-lost="true"] :is(.otl-team-name, .otl-fig-num) { color: var(--ot-muted); font-weight: 500; }
`;

/** One side of a game. */
export interface GameSide {
  readonly team: number;
  readonly name: string;
  /** The score as text, or null before there is one to show. */
  readonly points: string | null;
}

/** A game as a scoreboard: a line for each team, the winner's first and stronger. */
export function GameRows(props: {
  readonly sides: readonly GameSide[];
  /** The number of the team that won; null for a tie or a game not played yet. */
  readonly winner: number | null;
  readonly mine: number | null;
  /** The game that leads a page: larger. */
  readonly lead?: boolean;
}): JSX.Element {
  const { winner, lead } = props;
  return (
    <>
      {props.sides.map((side) => (
        <span
          key={side.team}
          class="otl-gameside"
          data-lead={lead}
          data-lost={winner !== null && winner !== side.team}
        >
          <TeamDisc
            team={side.team}
            name={side.name}
            mine={side.team === props.mine}
            size={lead === true ? "m" : "s"}
          />
          <span class="otl-team-name">{side.name}</span>{" "}
          {side.points !== null && <span class="otl-fig-num">{side.points}</span>}
        </span>
      ))}
    </>
  );
}
