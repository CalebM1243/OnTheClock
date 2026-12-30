/** The season of a finished draft, one week at a time. */
import type { JSX, RefObject } from "preact";

import type { PastYearBoard, PastYearGame, PastYearSeason, PastYearWeek } from "../core/api.gen";
import { place } from "../rewind/load";
import { Face } from "./face";
import { points, record, teamName } from "./words";

export interface SeasonProps {
  readonly board: PastYearBoard;
  readonly season: PastYearSeason;
  /** The place of the week on screen. */
  readonly at: number;
  readonly onWeek: (at: number) => void;
  readonly title: RefObject<HTMLHeadingElement | null>;
}

const ours = (week: PastYearWeek | undefined, seat: number): PastYearGame | undefined =>
  week?.games.find((g) => g.home === seat || g.away === seat);

export function Season(props: SeasonProps): JSX.Element {
  const { board, season, at, onWeek } = props;
  const week = season.weeks[at];
  if (week === undefined) return <></>;
  const playoffs = season.weeks.findIndex((w) => w.playoffs);
  const end = season.weeks.length;
  const name = week.playoffs ? (at === end - 1 ? "The final" : "The semifinals") : "Regular season";
  return (
    <div class="otpy-season">
      <section class="ots-card otpy-week">
        <p class="otpy-note">{name}</p>
        <h2 ref={props.title}>Week {week.week}</h2>
        <Mine board={board} season={season} at={at} week={week} />
        <div class="otpy-buttons">
          <button type="button" class="ot-btn" data-kind="primary" onClick={() => onWeek(at + 1)}>
            {at + 1 === end ? "See how it ended" : "Next week"}
          </button>
          {at < playoffs && (
            <button type="button" class="ot-btn" onClick={() => onWeek(playoffs)}>
              Skip to the playoffs
            </button>
          )}
          {at + 1 < end && (
            <button type="button" class="ot-btn" onClick={() => onWeek(end)}>
              Show me the end
            </button>
          )}
        </div>
      </section>
      {ours(week, board.seat) !== undefined && <LineUp board={board} season={season} week={week} />}
      <Standings board={board} week={week} />
      <Others board={board} week={week} />
    </div>
  );
}

/** The person's own game, or why there is none. */
function Mine(props: {
  readonly board: PastYearBoard;
  readonly season: PastYearSeason;
  readonly at: number;
  readonly week: PastYearWeek;
}): JSX.Element {
  const { board, season, at, week } = props;
  const { seat } = board;
  const game = ours(week, seat);
  if (game === undefined) {
    const before = season.weeks[at - 1];
    const lost = before?.playoffs === true && ours(before, seat) !== undefined;
    const came = week.table.findIndex((s) => s.seat === seat) + 1;
    return (
      <p class="otpy-line" aria-live="polite">
        {lost
          ? "You lost the semifinal, so you watch this one."
          : `You came ${place(came)} in the table. The first four play for the title.`}
      </p>
    );
  }
  const home = game.home === seat;
  const [me, them] = home ? [game.homePoints, game.awayPoints] : [game.awayPoints, game.homePoints];
  const result = game.winner === null ? "Tied" : game.winner === seat ? "Won" : "Lost";
  const best = [...week.lineup].sort((a, b) => b.points - a.points)[0];
  const name = season.team.find((p) => p.player === best?.player)?.name;
  return (
    <div aria-live="polite">
      <p class="otpy-score" data-result={result}>
        <span>
          You <b>{points(me)}</b>
        </span>
        <span class="otpy-result">{result}</span>
        <span>
          {teamName(home ? game.away : game.home, seat)} <b>{points(them)}</b>
        </span>
      </p>
      {best !== undefined && name !== undefined && (
        <p class="otpy-note">
          Your best: {name}, {points(best.points)} points.
        </p>
      )}
    </div>
  );
}

function LineUp(props: {
  readonly board: PastYearBoard;
  readonly season: PastYearSeason;
  readonly week: PastYearWeek;
}): JSX.Element {
  const names = new Map(props.season.team.map((p) => [p.player, p.name]));
  return (
    <section class="ots-card otpy-lineup">
      <h2>Your lineup</h2>
      <ul>
        {props.week.lineup.map(({ slot, player, points: scored }, i) => (
          <li key={i}>
            <span class="otpy-spot">{slot}</span>
            {player === null ? (
              <span class="otpy-empty">Nobody could play</span>
            ) : (
              <span class="otpy-man">
                <Face board={props.board} player={player} size="s" />
                <b>{names.get(player)}</b>
              </span>
            )}
            <span class="otpy-points">{points(scored)}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Standings(props: {
  readonly board: PastYearBoard;
  readonly week: PastYearWeek;
}): JSX.Element {
  const { board, week } = props;
  return (
    <section class="ots-card otpy-table">
      <h2>{week.playoffs ? "The final table" : "The table"}</h2>
      <table>
        <thead>
          <tr>
            <th scope="col">
              <span class="ot-sr">Place</span>
            </th>
            <th scope="col">Team</th>
            <th scope="col">Record</th>
            <th scope="col">Points</th>
          </tr>
        </thead>
        <tbody>
          {week.table.map((row, i) => (
            <tr key={row.seat} data-mine={row.seat === board.seat || undefined}>
              <td>{i + 1}</td>
              <th scope="row">{teamName(row.seat, board.seat)}</th>
              <td>{record(row)}</td>
              <td>{points(row.points)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function Others(props: {
  readonly board: PastYearBoard;
  readonly week: PastYearWeek;
}): JSX.Element | null {
  const { board, week } = props;
  const rest = week.games.filter((g) => g !== ours(week, board.seat));
  if (rest.length === 0) return null;
  const side = (seat: number, scored: number, won: boolean): JSX.Element => {
    const text = `${teamName(seat, board.seat)} ${points(scored)}`;
    return won ? <b>{text}</b> : <span>{text}</span>;
  };
  return (
    <section class="ots-card otpy-others">
      <h2>{rest.length === 1 ? "The other game" : "The other games"}</h2>
      <ul>
        {rest.map((g) => (
          <li key={g.home}>
            {side(g.home, g.homePoints, g.winner === g.home)}
            {side(g.away, g.awayPoints, g.winner === g.away)}
          </li>
        ))}
      </ul>
    </section>
  );
}
