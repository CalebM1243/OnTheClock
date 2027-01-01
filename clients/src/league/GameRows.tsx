/** A game as a scoreboard, for the League pages that list games (Week recap, Rivalries). */
import type { JSX } from "preact";

import { TeamDisc } from "../site/TeamDisc";
import { TeamTap } from "./TeamTap";

/** In the League page's own styles (main.tsx). */
export const GAME_CSS = `.otl-game { flex: 1 1 0; min-width: 0; display: flex; flex-direction: column; gap: var(--ot-space-2); }
.otl-gameside { display: flex; flex-wrap: wrap; align-items: center; justify-content: flex-end; gap: var(--ot-space-2); min-width: 0; }
.otl-gameside .otl-team-name { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; flex: 1 1 calc(88 * var(--ot-u)); min-width: 0; overflow: hidden; overflow-wrap: anywhere; text-wrap: balance; line-height: 1.2; }
.otl-gameleft { flex: none; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otl-gameside[data-lost="true"] :is(.otl-team-name, .otl-fig-num) { color: var(--ot-muted); font-weight: 500; }
/* A list of games, each in a panel of its own, as "Around the league" has them; yours outlined. */
.otl-teams.otl-scoreboxes { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--ot-space-3); }
.otl-teams > li.otl-scorebox.otl-scorebox { padding: var(--ot-space-3); border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); background: var(--ot-raised); }
.otl-teams > li.otl-scorebox.otl-scorebox[data-mine] { border-color: var(--ot-accent-mark); }
`;

/** One side of a game. */
export interface GameSide {
  readonly team: number;
  readonly name: string;
  /** The score as text, or null before there is one to show. */
  readonly points: string | null;
  /** Said in place of the name ("You"); the disc keeps the name's letters. */
  readonly shown?: string | undefined;
  /** While the week runs: "3 left". */
  readonly left?: string | null;
}

/** A game as a scoreboard: a line for each team, the winner's first and stronger. */
export function GameRows(props: {
  readonly sides: readonly GameSide[];
  /** The number of the team that won; null for a tie or a game not played yet. */
  readonly winner: number | null;
  readonly mine: number | null;
  /** Each disc opens its team's view. */
  readonly opens?: boolean;
}): JSX.Element {
  const { winner } = props;
  const Disc = props.opens === true ? TeamTap : TeamDisc;
  return (
    <>
      {props.sides.map((side) => (
        <span
          key={side.team}
          class="otl-gameside"
          data-lost={winner !== null && winner !== side.team}
        >
          <Disc team={side.team} name={side.name} mine={side.team === props.mine} size="s" alone />
          <span class="otl-team-name">{side.shown ?? side.name}</span>{" "}
          {side.left && <span class="otl-gameleft">{side.left}</span>}{" "}
          {side.points !== null && <span class="otl-fig-num">{side.points}</span>}
        </span>
      ))}
    </>
  );
}
