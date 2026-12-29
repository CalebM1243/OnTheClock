/** The rookies, as one table where there is room and as cards where there isn't. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { Rookie } from "../core/api.gen";
import { Card, TableRow, type RowProps } from "./Rows";
import { ariaSort, arrow, type Sorting } from "./sorting";
import { ORDER_WORDS, type Order } from "./words";

const WIDE = "(min-width: 900px)";

export function useWide(): boolean {
  const asks = typeof matchMedia === "function";
  const [wide, setWide] = useState(() => asks && matchMedia(WIDE).matches);
  useEffect(() => {
    if (!asks) return undefined;
    const media = matchMedia(WIDE);
    const changed = (): void => setWide(media.matches);
    media.addEventListener("change", changed);
    return () => media.removeEventListener("change", changed);
  }, [asks]);
  return wide;
}

type Shared = Omit<RowProps, "player">;

interface ListProps extends Shared {
  readonly players: readonly Rookie[];
  /** Those without numbers, under their own heading. */
  readonly later: readonly Rookie[];
  readonly sorting: Sorting;
  readonly onOrder: (order: Order) => void;
  /** What a screen reader calls the table. */
  readonly label: string;
}

/** A column's head that is also a way to order the list. */
function Head(props: ListProps & { readonly order: Order }): JSX.Element {
  const { order, sorting } = props;
  const chosen = sorting.order === order;
  return (
    <th scope="col" aria-sort={chosen ? ariaSort(sorting) : undefined}>
      <button type="button" onClick={() => props.onOrder(order)}>
        {ORDER_WORDS[order]}
        <span aria-hidden="true">{chosen ? ` ${arrow(sorting)}` : ""}</span>
      </button>
    </th>
  );
}

function Body(props: ListProps & { readonly of: readonly Rookie[] }): JSX.Element {
  return (
    <>
      {props.of.map((player) => (
        <TableRow key={player.playerId} {...props} player={player} />
      ))}
    </>
  );
}

function Table(props: ListProps): JSX.Element {
  const columns = 6 + (props.days === null ? 0 : 1) + (props.charts ? 1 : 0);
  return (
    <div class="ots-card otr-list">
      <table class="otr-table" aria-label={props.label}>
        <thead>
          <tr>
            <th scope="col">Player</th>
            <Head {...props} order="rank" />
            <Head {...props} order="adp" />
            {props.days !== null && <th scope="col">Moved in {props.days} days</th>}
            <Head {...props} order="points" />
            {props.charts && <th scope="col">Depth chart</th>}
            <Head {...props} order="draft" />
            <th scope="col">
              <span class="ot-sr">My list</span>
            </th>
          </tr>
        </thead>
        {props.players.length > 0 && (
          <tbody>
            <Body {...props} of={props.players} />
          </tbody>
        )}
        {props.later.length > 0 && (
          <tbody>
            <tr class="otr-split">
              <th scope="colgroup" colSpan={columns}>
                No numbers yet
              </th>
            </tr>
            <Body {...props} of={props.later} />
          </tbody>
        )}
      </table>
    </div>
  );
}

function Cards(props: ListProps & { readonly of: readonly Rookie[]; readonly name: string }) {
  return (
    <ul class="ots-card otr-list" aria-label={props.name}>
      {props.of.map((player) => (
        <Card key={player.playerId} {...props} player={player} />
      ))}
    </ul>
  );
}

export function Players(props: ListProps & { readonly wide: boolean }): JSX.Element {
  if (props.wide) return <Table {...props} />;
  return (
    <>
      {props.players.length > 0 && <Cards {...props} of={props.players} name={props.label} />}
      {props.later.length > 0 && (
        <>
          <h3 class="otr-later">No numbers yet</h3>
          <Cards {...props} of={props.later} name="No numbers yet" />
        </>
      )}
    </>
  );
}
