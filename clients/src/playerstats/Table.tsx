/** The table itself: a face and name that stay put while the numbers slide, column heads
 * that sort, and the sorted column tinted by size. 50 rows at first, then "Show more". */
import { useKeptPlace } from "../site/AgainButton";
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { PlayerStatsOut, StatRowOut } from "../core/api.gen";
import { Tap } from "../player/Tap";
import { useAddedRows } from "../ui/added-rows";
import { groupsFor, isFew, shownValue, valueOf, type Column, type Dir, type Key } from "./columns";
import type { Position } from "./load";

/** Rows shown at first, and added by each "Show more". */
export const PAGE = 50;

export interface TableProps {
  readonly rows: readonly StatRowOut[];
  readonly source: PlayerStatsOut["source"];
  readonly position: Position;
  readonly more?: boolean;
  readonly sort: Key;
  readonly dir: Dir;
  /** The player the address asked for. */
  readonly at: string | null;
  readonly onSort: (key: Key) => void;
}

/** The colour behind a sorted number: the more of the most shown, the stronger. */
export function tint(value: number | null, most: number): string | undefined {
  if (value === null || most <= 0 || value <= 0) return undefined;
  const share = Math.round(Math.min(1, value / most) * 100);
  return `color-mix(in srgb, var(--ot-accent-bg) ${share}%, transparent)`;
}

export function StatsTable(props: TableProps): JSX.Element {
  const { rows, at, sort } = props;
  // By his number, or by name from a site that numbers players its own way.
  const found = rows.findIndex((row) => row.playerId === at || row.name === at);
  const [shown, setShown] = useState(() => Math.max(PAGE, found + 1));
  const added = useAddedRows(shown);
  const marked = useRef<HTMLTableRowElement>(null);
  useEffect(() => {
    marked.current?.scrollIntoView({ block: "center", inline: "nearest" });
  }, [at]);
  const groups = groupsFor(props.position, props.more);
  const columns = groups.flatMap((group) => group.columns);
  const most =
    sort === "name"
      ? 0
      : rows.reduce(
          (top, row) => (isFew(row, sort) ? top : Math.max(top, valueOf(row, sort) ?? 0)),
          0,
        );
  return (
    <section class="ots-card otps" aria-label="Player stats">
      <div class="otps-scroll" tabIndex={0} role="region" aria-label="Stats table">
        <table class="otps-table">
          <Heads {...props} />
          <tbody>
            {rows.slice(0, shown).map((row) => (
              <Row
                key={row.playerId}
                row={row}
                source={props.source}
                columns={columns}
                sort={sort}
                most={most}
                mark={found >= 0 && row === rows[found] ? marked : undefined}
              />
            ))}
          </tbody>
        </table>
      </div>
      {rows.length > shown && (
        <button
          type="button"
          class="ot-btn"
          onClick={(e) => {
            added(e.currentTarget, shown);
            setShown(shown + PAGE);
          }}
        >
          Show more
        </button>
      )}
    </section>
  );
}

function Head(props: {
  readonly name: Key;
  readonly short: string;
  readonly said: string;
  readonly sort: Key;
  readonly dir: Dir;
  readonly onSort: (key: Key) => void;
}): JSX.Element {
  const sorted = props.sort === props.name;
  const order = props.dir === "up" ? "ascending" : "descending";
  // The table is drawn anew in its new order: the keyboard comes back to this heading.
  const ref = useRef<HTMLButtonElement>(null);
  const what = `sort ${props.name}`;
  useKeptPlace(what, ref);
  return (
    <th scope="col" aria-sort={sorted ? order : undefined}>
      <button
        ref={ref}
        type="button"
        data-asks={what}
        aria-label={props.said}
        onClick={() => props.onSort(props.name)}
      >
        {props.short}
      </button>
    </th>
  );
}

function Heads(props: TableProps): JSX.Element {
  const { sort, dir, onSort } = props;
  const groups = groupsFor(props.position, props.more);
  return (
    <thead>
      <tr class="otps-groups">
        <td />
        {groups.map((group) => (
          <th key={group.label} scope="colgroup" colSpan={group.columns.length}>
            {group.label}
          </th>
        ))}
      </tr>
      <tr>
        <Head name="name" short="Player" said="Name" sort={sort} dir={dir} onSort={onSort} />
        {groups.flatMap((group) =>
          group.columns.map((column) => (
            <Head
              key={column.key}
              name={column.key}
              short={column.short}
              said={`${group.label} ${column.said}`.trim()}
              sort={sort}
              dir={dir}
              onSort={onSort}
            />
          )),
        )}
      </tr>
    </thead>
  );
}

/** Both of the traps a row's title explains: the dash, and a player who changed clubs. */
export function titleOf(row: StatRowOut): string | undefined {
  return row.clubs.length > 1 ? `Played for ${row.clubs.join(" and ")}` : undefined;
}

function Row(props: {
  readonly row: StatRowOut;
  readonly source: PlayerStatsOut["source"];
  readonly columns: readonly Column[];
  readonly sort: Key;
  readonly most: number;
  readonly mark: { current: HTMLTableRowElement | null } | undefined;
}): JSX.Element {
  const { row, sort } = props;
  // In the oldest seasons a player no longer around keeps the files' number ("00-0012345"):
  // no face and no view for him.
  const playerId = /^\d+$/.test(row.playerId) || props.source !== "best" ? row.playerId : "";
  return (
    <tr
      {...(props.mark && { ref: props.mark })}
      title={titleOf(row)}
      data-at={props.mark !== undefined}
    >
      <th scope="row">
        <span class="otps-who ot-taps">
          <Tap player={{ playerId, name: row.name, position: row.position, team: row.team }} />
          <span class="otps-words">
            <span class="otps-name">{row.name}</span>
            <span class="op-meta">
              <span class="op-pos" data-pos={row.position}>
                {row.position}
              </span>{" "}
              {row.team !== null && <span>{row.team}</span>}
            </span>
          </span>
        </span>
      </th>
      {props.columns.map((column) => {
        const value = valueOf(row, column.key);
        const sorted = column.key === sort;
        const few = isFew(row, column.key);
        const background = sorted && !few ? tint(value, props.most) : undefined;
        return (
          <td
            key={column.key}
            data-sorted={sorted}
            data-few={few || undefined}
            style={background === undefined ? undefined : { background }}
          >
            {shownValue(column.key, value)}
          </td>
        );
      })}
    </tr>
  );
}
