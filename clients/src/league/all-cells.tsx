/** The pieces both tables of "All players" are made of. */
import type { JSX } from "preact";

import type { PlayerRowOut } from "../core/api.gen";
import { Tap } from "../player/Tap";
import { teamLetters } from "../site/TeamDisc";
import { PlayerMeta } from "../ui/PlayerMeta";
import { meetsOf } from "./Meets";
import { LEAST_FIRST, type ListSort } from "./players-load";
import type { UseColumn } from "./use-columns";

/** How the list is ordered. */
export interface Order {
  readonly sort: ListSort;
  readonly flipped: boolean;
}

export const direction = ({ sort, flipped }: Order): "ascending" | "descending" =>
  LEAST_FIRST.has(sort) !== flipped ? "ascending" : "descending";

/** Who has him, in the Waivers page's words for a free player who can't just be added. */
export function holder(row: PlayerRowOut): string {
  if (row.status === "yours") return "Yours";
  if (row.status === "taken") return row.owner ?? "Taken";
  if (row.addable === "claim") return "On waivers";
  return row.addable === "no" ? "Can't add today" : "Free";
}

export const points = (value: number | null | undefined): string =>
  value === null || value === undefined ? "–" : value.toFixed(1);

/** A count, a share of snaps as a percentage, or a dash where the stats don't say. */
export function used(row: PlayerRowOut, column: UseColumn): string {
  const value = row.use?.[column.key] ?? null;
  if (value === null) return "–";
  return column.key === "snaps" ? `${value}%` : `${value}`;
}

export const cell = (wide: boolean, by: boolean): string =>
  `num${wide ? " otl-all-wide" : ""}${by ? " otl-all-by" : ""}`;

/** Who has him as a mark, so a free player stands out from a rostered one. On a phone the
 * team that has him is its disc alone. */
function Holder({ row }: { readonly row: PlayerRowOut }): JSX.Element {
  const said = holder(row);
  if (row.status === "taken") {
    return (
      <span class="otl-all-owner">
        <span class="otl-all-badge" data-letters={teamLetters(said)} aria-hidden="true" />
        <span class="otl-all-owner-name">{said}</span>
      </span>
    );
  }
  const mark = row.status === "yours" ? "otl-all-yours" : said === "Free" && "otl-all-is-free";
  return mark === false ? <span>{said}</span> : <span class={mark}>{said}</span>;
}

/** Every tenth place is numbered. */
const tenth = (place: number): string => (place % 10 === 0 ? String(place) : "");

export function Who(props: {
  readonly row: PlayerRowOut;
  /** Where he stands in the list, from 1. */
  readonly place: number;
  readonly games?: boolean;
  /** His opponent has a column of its own. */
  readonly bare?: boolean;
}): JSX.Element {
  const { row } = props;
  const played = row.games === 1 ? "in 1 game" : `in ${row.games} games`;
  return (
    <th role="rowheader" scope="row">
      <span class="otl-all-who ot-taps">
        <span class="otl-all-place" aria-hidden="true" data-place={tenth(props.place)} />
        <Tap player={row} />
        <span class="otl-all-name">
          <strong>{row.name}</strong>
          <PlayerMeta
            player={row}
            meets={props.bare === true ? undefined : meetsOf(row)}
            short
            notes={[<Holder key="holder" row={row} />, ...(props.games ? [played] : [])]}
          />
        </span>
      </span>
    </th>
  );
}

/** A column's heading that sorts by it; a second press turns it round. */
export function Heading(props: {
  readonly order: Order;
  readonly by: ListSort;
  readonly label: string;
  /** Said in place of a shortened label. */
  readonly said?: string | undefined;
  readonly onSort: (sort: ListSort) => void;
  readonly wide?: boolean;
}): JSX.Element {
  const sorted = props.order.sort === props.by;
  return (
    <th
      role="columnheader"
      scope="col"
      class={props.wide === true ? "otl-all-wide" : undefined}
      aria-sort={sorted ? direction(props.order) : undefined}
    >
      <button type="button" onClick={() => props.onSort(props.by)}>
        {props.said === undefined ? (
          props.label
        ) : (
          <>
            <span aria-hidden="true">{props.label}</span>
            <span class="ot-sr">{props.said}</span>
          </>
        )}
      </button>
    </th>
  );
}

/** What a screen reader hears the table called. */
export function captionOf(what: string, label: string, order: Order): string {
  const way = direction(order) === "ascending" ? "smallest first" : "most first";
  const by = order.sort === "name" || order.sort === "opponent" ? "from A" : way;
  return `${what}, sorted by ${label}, ${order.flipped && by === "from A" ? "from Z" : by}`;
}
