/** "All players" on a laptop (issue #2949): one table with whom he plays, what he has
 * scored, what he was given and how many Sleeper leagues have him, side by side. */
import type { ComponentChildren, JSX } from "preact";

import type { PlayerRowOut } from "../core/api.gen";
import { captionOf, cell, Heading, points, used, Who, type Order } from "./all-cells";
import { meetsOf } from "./Meets";
import type { ListPosition, ListSort } from "./players-load";
import { hasUse, useColumns } from "./use-columns";

interface Column {
  readonly sort: ListSort;
  readonly label: string;
  readonly said?: string | undefined;
  /** Whether this row has the figure: a column that no row has is left out. */
  readonly has: (row: PlayerRowOut) => boolean;
  readonly show: (row: PlayerRowOut) => ComponentChildren;
}

interface Group {
  readonly name: string;
  readonly columns: readonly Column[];
}

const is = (value: unknown): boolean => value !== null && value !== undefined;

function figure(
  sort: ListSort,
  label: string,
  said: string | undefined,
  of: (row: PlayerRowOut) => number | null | undefined,
  show: (row: PlayerRowOut) => ComponentChildren = (row) => of(row) ?? "–",
): Column {
  return { sort, label, said, has: (row) => is(of(row)), show };
}

const changed = (value: number | null | undefined): string =>
  value === null || value === undefined ? "–" : value > 0 ? `+${value}%` : `${value}%`;

const percent = (value: number | null | undefined): string =>
  value === null || value === undefined ? "–" : `${value}%`;

const THIS_WEEK: Group = {
  name: "This week",
  columns: [
    {
      sort: "opponent",
      label: "Opp",
      said: "Opponent",
      has: (row) => is(row.meets),
      show: (row) => meetsOf(row) ?? "–",
    },
    figure(
      "ahead",
      "Exp",
      "Expected points",
      (r) => r.expected,
      (r) => points(r.expected),
    ),
  ],
};

const SO_FAR: Group = {
  name: "So far",
  columns: [
    figure(
      "points",
      "Pts",
      "Points",
      (r) => r.points,
      (r) => points(r.points),
    ),
    figure(
      "per_game",
      "Per gm",
      "Points per game",
      (r) => r.perGame,
      (r) => points(r.perGame),
    ),
    figure(
      "games",
      "Gms",
      "Games",
      (r) => r.games || null,
      (r) => r.games,
    ),
    figure(
      "last",
      "Last",
      "Points last week",
      (r) => r.last,
      (r) => points(r.last),
    ),
  ],
};

const ON_SLEEPER: Group = {
  name: "On Sleeper",
  columns: [
    figure(
      "owned",
      "Own",
      "Owned on Sleeper",
      (r) => r.owned,
      (r) => percent(r.owned),
    ),
    figure(
      "started",
      "Start",
      "Started on Sleeper",
      (r) => r.started,
      (r) => percent(r.started),
    ),
    figure(
      "change",
      "+/-",
      "Change in a week on Sleeper",
      (r) => r.change,
      (r) => changed(r.change),
    ),
  ],
};

const BYE: Group = { name: "", columns: [figure("bye", "Bye", undefined, (r) => r.bye)] };

function useGroup(position: ListPosition | null): Group {
  const columns = hasUse(position) ? useColumns(position) : [];
  return {
    name: "Use",
    columns: columns.map((column) => ({
      sort: column.sort,
      label: column.label,
      said: column.said,
      has: (row) => is(row.use?.[column.key]),
      show: (row) => used(row, column),
    })),
  };
}

/** The groups with their columns worth showing: none that holds only dashes, unless the
 * list is sorted by it, and none about a week ahead when the season is finished. */
function groupsOf(
  rows: readonly PlayerRowOut[],
  over: boolean,
  use: Group,
  sort: ListSort,
): readonly Group[] {
  const all = over ? [SO_FAR, use] : [THIS_WEEK, SO_FAR, use, ON_SLEEPER, BYE];
  return all
    .map((group) => ({
      ...group,
      columns: group.columns.filter((c) => c.sort === sort || rows.some(c.has)),
    }))
    .filter((group) => group.columns.length > 0);
}

export function WideTable(props: {
  readonly rows: readonly PlayerRowOut[];
  readonly over: boolean;
  readonly position: ListPosition | null;
  readonly order: Order;
  readonly onSort: (sort: ListSort) => void;
}): JSX.Element {
  const { rows, order, onSort } = props;
  const groups = groupsOf(rows, props.over, useGroup(props.position), order.sort);
  const columns = groups.flatMap((group) => group.columns);
  const sorted = columns.find((c) => c.sort === order.sort);
  const label = order.sort === "name" ? "Player" : (sorted?.said ?? sorted?.label ?? "Points");
  return (
    <table role="table" class="otl-all otl-all-full">
      <caption class="ot-sr">{captionOf("All players", label, order)}</caption>
      <thead role="rowgroup">
        <tr role="row" class="otl-all-groups">
          <td role="cell" />
          {groups.map((group) =>
            group.name === "" ? (
              <td key="bye" role="cell" />
            ) : (
              <th
                key={group.name}
                role="columnheader"
                scope="colgroup"
                colSpan={group.columns.length}
              >
                {group.name}
              </th>
            ),
          )}
        </tr>
        <tr role="row">
          <Heading order={order} by="name" label="Player" onSort={onSort} />
          {columns.map((column) => (
            <Heading
              key={column.sort}
              order={order}
              by={column.sort}
              label={column.label}
              said={column.said}
              onSort={onSort}
            />
          ))}
        </tr>
      </thead>
      <tbody role="rowgroup">
        {rows.map((row, i) => (
          <tr role="row" key={row.playerId}>
            <Who row={row} place={i + 1} bare />
            {columns.map((column) => (
              <td
                key={column.sort}
                role="cell"
                class={
                  column.sort === "opponent"
                    ? `${cell(false, column.sort === order.sort)} otl-all-meets`
                    : cell(false, column.sort === order.sort)
                }
              >
                {column.show(row)}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
