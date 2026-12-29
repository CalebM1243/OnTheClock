/** One teammate: both averages as bars with their counts, and the games behind them. */
import type { ComponentChildren, JSX } from "preact";

import type {
  PlayerSplits,
  SplitGame,
  SplitPlayer,
  SplitSide,
  TeammateSplit,
} from "../core/api.gen";
import { Tap, TapName, type TapPlayer } from "../player/Tap";

/** Him as the page's taps want him: ESPN numbers players its own way. */
export function tapOf(player: SplitPlayer, platform: string): TapPlayer {
  const espn = player.espnId === null ? "" : String(player.espnId);
  return {
    playerId: platform === "espn" ? espn : player.playerId,
    name: player.name,
    position: player.position,
    team: player.team === "" ? null : player.team,
  };
}

export const games = (count: number): string => `${count} game${count === 1 ? "" : "s"}`;

/** "6.5 targets, 1 carry", leaving out what he had none of. */
export function use(side: SplitSide): string {
  const parts = [];
  if (side.targets > 0) parts.push(`${side.targets} target${side.targets === 1 ? "" : "s"}`);
  if (side.carries > 0) parts.push(`${side.carries} ${side.carries === 1 ? "carry" : "carries"}`);
  return parts.length === 0 ? "" : `${parts.join(", ")} a game`;
}

export function Bar(props: {
  readonly label: string;
  readonly side: SplitSide;
  readonly most: number;
  readonly lit: boolean;
}): JSX.Element {
  const { side, most } = props;
  const width = most <= 0 ? 0 : Math.max((100 * side.points) / most, 0);
  return (
    <>
      <dt>{props.label}</dt>
      <dd>
        <span
          class="otsp-bar"
          data-lit={props.lit || undefined}
          style={{ width: `${width}%` }}
          aria-hidden="true"
        />
      </dd>
      <dd class="otsp-num">{`${side.points} · ${games(side.games)}`}</dd>
      {use(side) !== "" && <dd class="otsp-use">{use(side)}</dd>}
    </>
  );
}

export function Bars(props: { readonly split: TeammateSplit }): JSX.Element {
  const { withHim, withoutHim } = props.split;
  const most = Math.max(withHim.points, withoutHim.points);
  return (
    <dl class="otsp-bars">
      <Bar label="With" side={withHim} most={most} lit={withHim.points >= withoutHim.points} />
      <Bar label="Without" side={withoutHim} most={most} lit={withoutHim.points > withHim.points} />
    </dl>
  );
}

/** "@ KC", "vs DEN", or nothing when the schedule wasn't read. */
export const where = (game: SplitGame): string =>
  game.opponent === null ? "" : `${game.home === true ? "vs" : "@"} ${game.opponent}`;

/** "With", "Without", or "" for a week that counts for neither. */
export function side(split: TeammateSplit, week: number): string {
  if (split.weeksWith.includes(week)) return "With";
  return split.weeksWithout.includes(week) ? "Without" : "";
}

function Game(props: { readonly game: SplitGame; readonly split: TeammateSplit }): JSX.Element {
  const { game } = props;
  const notes = [game.week === 18 ? "not averaged" : side(props.split, game.week)];
  if (game.leftEarly) notes.push("left early");
  const said = notes.filter(Boolean).join(", ");
  return (
    <tr>
      <th scope="row">
        {`Week ${game.week} ${where(game)}`}
        {said !== "" && <small>{said}</small>}
      </th>
      <td>{game.points}</td>
      <td>{game.targets}</td>
      <td>{game.carries}</td>
      <td>{game.snaps === null ? "" : `${game.snaps}%`}</td>
    </tr>
  );
}

export function Games(props: {
  readonly splits: PlayerSplits;
  readonly split: TeammateSplit;
}): JSX.Element {
  return (
    <table class="otsp-games">
      <thead>
        <tr>
          <th scope="col">Game</th>
          <th scope="col">Points</th>
          <th scope="col">Targets</th>
          <th scope="col">Carries</th>
          <th scope="col">Snaps</th>
        </tr>
      </thead>
      <tbody>
        {props.splits.games.map((game) => (
          <Game key={game.week} game={game} split={props.split} />
        ))}
      </tbody>
    </table>
  );
}

export function Who(props: {
  readonly player: SplitPlayer;
  readonly platform: string;
  readonly children?: ComponentChildren;
}): JSX.Element {
  const player = tapOf(props.player, props.platform);
  return (
    <div class="otsp-who ot-taps">
      <Tap player={player} size="s" />
      <span>
        <TapName player={player} beside />
        {props.children}
      </span>
    </div>
  );
}

export function Teammates(props: {
  readonly splits: PlayerSplits;
  readonly platform: string;
}): JSX.Element {
  return (
    <ul class="otsp-list">
      {props.splits.teammates.map((split) => (
        <li key={split.player.playerId} class="otsp">
          <Who player={split.player} platform={props.platform} />
          <Bars split={split} />
          <details>
            <summary>The games</summary>
            <Games splits={props.splits} split={split} />
          </details>
        </li>
      ))}
    </ul>
  );
}

/** "At home 14.2 (7 games), away 11.9 (6 games)". */
export function homeAway(splits: PlayerSplits): string {
  const parts = [];
  if (splits.home !== null) {
    parts.push(`At home ${splits.home.points} (${games(splits.home.games)})`);
  }
  if (splits.away !== null) parts.push(`away ${splits.away.points} (${games(splits.away.games)})`);
  const said = parts.join(", ");
  return said.charAt(0).toUpperCase() + said.slice(1);
}
