/** The draft board: a column a team, a row a round. Cells are buttons in the hosting
 * window, where a tap changes a pick; on the TV they are only read. */
import type { JSX } from "preact";

import { shortName } from "./exports";
import { type Draft, onClock, pickAt, pickLabel, type Setup, teamName } from "./model";

/** "1.03, Gravy Boat: Ja'Marr Chase" for a screen reader. */
function words(draft: Draft, pickNo: number, column: number): string {
  const { setup } = draft;
  const entry = draft.picks[pickNo];
  const owner = draft.owners[pickNo] ?? column;
  const who = entry === undefined ? "empty" : entry.player.name;
  return `Pick ${pickLabel(setup, pickNo)}, ${teamName(setup, owner)}: ${who}`;
}

function Inside(props: { readonly draft: Draft; readonly pickNo: number }): JSX.Element {
  const { draft, pickNo } = props;
  const entry = draft.picks[pickNo];
  const traded = draft.owners[pickNo];
  return (
    <>
      <span class="oth-no">
        {pickLabel(draft.setup, pickNo)}
        {traded === undefined ? "" : ` to ${teamName(draft.setup, traded)}`}
        {entry?.kept === true ? " kept" : ""}
      </span>
      {entry === undefined ? (
        <span class="oth-player">{draft.skipped.includes(pickNo) ? "Skipped" : ""}</span>
      ) : (
        <>
          <span class="oth-player">{shortName(entry.player.name, entry.player.position)}</span>
          <span class="oth-pos">
            {[entry.player.position, entry.player.team].filter(Boolean).join(" ")}
          </span>
        </>
      )}
    </>
  );
}

function Cell(props: {
  readonly draft: Draft;
  readonly round: number;
  readonly column: number;
  readonly now: number | null;
  readonly onPick: ((pickNo: number) => void) | undefined;
}): JSX.Element {
  const { draft, onPick } = props;
  const pickNo = pickAt(draft.setup, props.round, props.column);
  const position = draft.picks[pickNo]?.player.position.toLowerCase();
  return (
    <td data-pos={position} data-now={pickNo === props.now ? "" : undefined}>
      {onPick === undefined ? (
        <div class="oth-cell">
          <Inside draft={draft} pickNo={pickNo} />
        </div>
      ) : (
        <button
          type="button"
          class="oth-cell"
          aria-label={words(draft, pickNo, props.column)}
          onClick={() => onPick(pickNo)}
        >
          <Inside draft={draft} pickNo={pickNo} />
        </button>
      )}
    </td>
  );
}

const upTo = (count: number): number[] => Array.from({ length: count }, (_, at) => at);

export function Board(props: {
  readonly draft: Draft;
  readonly onPick?: (pickNo: number) => void;
}): JSX.Element {
  const { draft, onPick } = props;
  const setup: Setup = draft.setup;
  const now = onClock(draft);
  const columns = upTo(setup.teams.length);
  return (
    <div class="oth-scroll" tabIndex={0} role="region" aria-label="Draft board">
      <table class="oth-board">
        <thead>
          <tr>
            {columns.map((column) => (
              <th key={column} scope="col">
                {teamName(setup, column)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {upTo(setup.rounds).map((round) => (
            <tr key={round}>
              {columns.map((column) => (
                <Cell
                  key={column}
                  draft={draft}
                  round={round + 1}
                  column={column}
                  now={now}
                  onPick={onPick}
                />
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
