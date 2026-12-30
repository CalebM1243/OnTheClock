/** How it ended: the place, the team with where each man finished, and the picks that made
 * or broke it. It says nothing of our advice, which had no part in it. */
import type { JSX, RefObject } from "preact";

import type { PastYearBoard, PastYearPick, PastYearSeason } from "../core/api.gen";
import { ShareButton } from "../share/OpenShare";
import { Face } from "./face";
import { endLine, finished, fromTo, points, record, teamName } from "./words";

export interface EndProps {
  readonly board: PastYearBoard;
  readonly season: PastYearSeason;
  readonly title: RefObject<HTMLHeadingElement | null>;
  readonly onSameYear: () => void;
  readonly onAnotherYear: () => void;
}

export function End(props: EndProps): JSX.Element {
  const { board, season } = props;
  const mine = season.weeks.at(-1)?.table.find((row) => row.seat === board.seat);
  const { passedOn } = season;
  return (
    <div class="otpy-end">
      <section class="ots-card otpy-week">
        <p class="otpy-note">
          {board.year === null ? `The year was ${season.year}` : `The ${season.year} season`}
        </p>
        <h2 ref={props.title}>{endLine(season, board.teams)}</h2>
        {mine !== undefined && (
          <p class="otpy-line">
            {record(mine)}, {points(mine.points)} points.
            {season.champion !== board.seat &&
              ` ${teamName(season.champion, board.seat)} won the title.`}
          </p>
        )}
        <div class="otpy-buttons">
          <button type="button" class="ot-btn" data-kind="primary" onClick={props.onSameYear}>
            Same year again
          </button>
          <button type="button" class="ot-btn" onClick={props.onAnotherYear}>
            Another year
          </button>
          <ShareButton
            load={() => import("./share").then((m) => m.PastYearSheet)}
            sheet={{ season, teams: board.teams, seat: board.seat }}
          />
        </div>
      </section>
      <div class="otpy-picks">
        <Told board={board} name="Your best pick" pick={season.best} />
        <Told board={board} name="Your worst pick" pick={season.worst} />
        {passedOn !== null && (
          <section class="ots-card">
            <h2>The one you passed on</h2>
            <p class="otpy-line otpy-man">
              <Face board={board} player={passedOn.man.player} size="m" />
              {passedOn.man.name}
            </p>
            <p class="otpy-note">
              {points(passedOn.man.points)} points, taken{" "}
              {after(passedOn.man.no - passedOn.mine.no)} your {passedOn.mine.name} (
              {points(passedOn.mine.points)}).
            </p>
          </section>
        )}
      </div>
      <Team board={board} team={season.team} />
    </div>
  );
}

const after = (picks: number): string => (picks === 1 ? "right after" : `${picks} picks after`);

function Told(props: {
  readonly board: PastYearBoard;
  readonly name: string;
  readonly pick: PastYearPick;
}): JSX.Element {
  const { pick } = props;
  return (
    <section class="ots-card">
      <h2>{props.name}</h2>
      <p class="otpy-line otpy-man">
        <Face board={props.board} player={pick.player} size="m" />
        {pick.name}
      </p>
      <p class="otpy-note">
        Round {pick.round}. {fromTo(pick)}.
      </p>
    </section>
  );
}

function Team(props: {
  readonly board: PastYearBoard;
  readonly team: readonly PastYearPick[];
}): JSX.Element {
  const { board, team } = props;
  return (
    <section class="ots-card otpy-table">
      <h2>Your team</h2>
      <table>
        <thead>
          <tr>
            <th scope="col">
              <span class="ot-sr">Round</span>
            </th>
            <th scope="col">Player</th>
            <th scope="col">Drafted</th>
            <th scope="col">Finished</th>
            <th scope="col">Points</th>
          </tr>
        </thead>
        <tbody>
          {team.map((pick) => (
            <tr key={pick.player}>
              <td>{pick.round}</td>
              <th scope="row">
                <span class="otpy-man">
                  <Face board={board} player={pick.player} size="s" />
                  {pick.name}
                </span>
              </th>
              <td>
                {pick.position}
                {pick.draftedAs}
              </td>
              <td>{pick.finished === null ? "Didn't play" : finished(pick)}</td>
              <td>{points(pick.points)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p class="otpy-note">
        Points are from the weeks this league played. The finish is over the whole NFL season.
      </p>
    </section>
  );
}
