/** What the Steady page draws once it has a list: the choices, then each player as a
 * strip of dots, one a game, on one scale, with the middle half of his games as a bar. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { SteadyListOut, SteadyRowOut } from "../core/api.gen";
import { Tap } from "../player/Tap";
import { PlayerMeta } from "../ui/PlayerMeta";
import { PlayerPic } from "../ui/PlayerPic";
import { emptyLine, sorted, teamLine, type Sort } from "./load";

/** How many players show before "Show all". */
export const FIRST = 40;

export type Scale = readonly [number, number];

export function scaleOf(rows: readonly SteadyRowOut[]): Scale {
  const points = rows.flatMap((row) => row.played.map((game) => game.points));
  return [Math.min(0, ...points), Math.max(1, ...points)];
}

function place(value: number, [from, to]: Scale): string {
  return `${(((value - from) / (to - from)) * 100).toFixed(2)}%`;
}

const oneDecimal = (value: number): string => (Math.round(value * 10) / 10).toString();

/** A picture of his games; the table under "His games" says the same in words. */
function Strip({ row, scale }: { row: SteadyRowOut; scale: Scale }): JSX.Element {
  return (
    <div class="ostd-strip" aria-hidden="true">
      <i
        class="ostd-usual"
        style={{ left: place(row.low, scale), right: `calc(100% - ${place(row.high, scale)})` }}
      />
      {row.played.map((game) => (
        <i
          key={game.week}
          class={game.fewSnaps ? "ostd-dot ostd-few" : "ostd-dot"}
          style={{ left: place(game.points, scale) }}
        />
      ))}
    </div>
  );
}

function Games({ row }: { row: SteadyRowOut }): JSX.Element {
  const [open, setOpen] = useState(false);
  return (
    <details class="ostd-games" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>
        His games<span class="ot-sr">: {row.name}</span>
      </summary>
      {open && (
        <table>
          <caption class="ot-sr">{row.name}'s points, week by week</caption>
          <thead>
            <tr>
              <th scope="col">Week</th>
              <th scope="col">Points</th>
            </tr>
          </thead>
          <tbody>
            {row.played.map((game) => (
              <tr key={game.week}>
                <th scope="row">{game.week}</th>
                <td>
                  {oneDecimal(game.points)}
                  {game.fewSnaps ? " (few snaps)" : ""}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </details>
  );
}

function Row(props: { row: SteadyRowOut; list: SteadyListOut; scale: Scale }): JSX.Element {
  const { row, list, scale } = props;
  const player = {
    playerId: row.playerId,
    name: row.name,
    position: list.position,
    team: row.team,
  };
  const missed = row.missed === 0 ? "" : `, ${row.missed} missed`;
  return (
    <li class="ots-card ostd-row">
      {/* The picture is the button; its press covers the name beside it too. */}
      <div class="ostd-who ot-taps">
        <Tap player={player} pic={<PlayerPic player={player} source="sleeper" />} />
        <div class="ostd-name">
          <h2>
            {row.name}
            {row.mine && <span class="ostd-mine">Yours</span>}
          </h2>
          <PlayerMeta player={player} />
        </div>
      </div>
      <p class="ostd-under">
        {row.games} games{missed} · middle {oneDecimal(row.median)} · usually {Math.round(row.low)}{" "}
        to {Math.round(row.high)} · best {oneDecimal(row.best)} · worst {oneDecimal(row.worst)}
      </p>
      <Strip row={row} scale={scale} />
      <ul class="ostd-marks">
        {list.marks.map((mark, i) => (
          <li key={mark}>
            <b>
              {row.reached[i]} of {row.games}
            </b>{" "}
            with {mark}+
          </li>
        ))}
        <li>
          <b>
            {row.starterWeeks} of {row.games}
          </b>{" "}
          in the week's top {list.starters}
        </li>
      </ul>
      <Games row={row} />
    </li>
  );
}

interface ChoicesProps {
  readonly list: SteadyListOut;
  readonly sort: Sort;
  readonly onSort: (sort: Sort) => void;
  readonly mine: boolean;
  readonly onMine: (mine: boolean) => void;
}

function Choices({ list, sort, onSort, mine, onMine }: ChoicesProps): JSX.Element {
  const sorts: readonly (readonly [Sort, string])[] = [
    ["steady", "Steadiest"],
    ["median", "Best middle game"],
    ...list.marks.map((mark, i) => [i as 0 | 1 | 2, `Most often ${mark}+`] as const),
  ];
  return (
    <div class="ostd-choices">
      <label>
        Sort by{" "}
        <select
          value={String(sort)}
          onChange={(e) => {
            const picked = sorts.find(([key]) => String(key) === e.currentTarget.value);
            if (picked !== undefined) onSort(picked[0]);
          }}
        >
          {sorts.map(([key, label]) => (
            <option key={key} value={String(key)}>
              {label}
            </option>
          ))}
        </select>
      </label>
      {list.players.some((row) => row.mine) && (
        <label class="ostd-check">
          <input type="checkbox" checked={mine} onChange={(e) => onMine(e.currentTarget.checked)} />{" "}
          Your team only
        </label>
      )}
    </div>
  );
}

export function SteadyList({ list }: { list: SteadyListOut }): JSX.Element {
  const [sort, setSort] = useState<Sort>("steady");
  const [mine, setMine] = useState(false);
  const [all, setAll] = useState(false);
  if (list.players.length === 0) return <p class="ots-card">{emptyLine(list)}</p>;
  const scale = scaleOf(list.players);
  const onlyMine = mine && list.players.some((row) => row.mine);
  const rows = sorted(
    list.players.filter((row) => !onlyMine || row.mine),
    sort,
  );
  const shown = all ? rows : rows.slice(0, FIRST);
  const line = teamLine(list);
  return (
    <>
      {line !== null && <p class="ostd-team">{line}</p>}
      <Choices list={list} sort={sort} onSort={setSort} mine={mine} onMine={setMine} />
      <p class="ostd-key">
        A dot is a game and the bar is the middle half of them, over {list.weeks} weeks. A hollow
        dot is a game he played few snaps of.
      </p>
      <ol class="ostd-list">
        {shown.map((row) => (
          <Row key={row.playerId} row={row} list={list} scale={scale} />
        ))}
      </ol>
      {shown.length < rows.length && (
        <button type="button" class="ot-btn" onClick={() => setAll(true)}>
          Show all {rows.length}
        </button>
      )}
    </>
  );
}
