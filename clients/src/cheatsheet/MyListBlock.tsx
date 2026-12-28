/** "My list" at the top of the cheat sheet, and the switch that leaves it off (#2538). */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { BoardPlayer } from "../core/api.gen";
import { bareId } from "../core/player-id";
import type { PlayerTag } from "../core/tags";
import type { TextStore } from "../dashboard/remembered";
import {
  entryFacts,
  listedIds,
  listOf,
  missingRows,
  ONE_COLUMN,
  unknownWords,
  type Listed,
} from "./my-list";
import { priceText, type Row } from "./sheet";
import { SheetName } from "./SheetName";

const KEY = "ontheclock.cheatsheet.mylist.v1";

export interface MyListState {
  readonly list: Listed;
  /** The listed players the sheet's own rows don't hold. */
  readonly others: readonly Row[];
  /** "Print my list". */
  readonly on: boolean;
  readonly turn: (on: boolean) => void;
}

/** The list for this sheet. The board is only read when a listed player is not on it. */
export function useMyList(
  tags: ReadonlyMap<string, PlayerTag>,
  rows: readonly Row[],
  season: string,
  loadNames: ((season: string) => Promise<readonly BoardPlayer[] | null>) | undefined,
  storage: TextStore | undefined,
): MyListState {
  const [on, setOn] = useState(() => storage?.getItem(KEY) !== "off");
  const [board, setBoard] = useState<readonly BoardPlayer[]>([]);
  const onSheet = new Set(rows.map((r) => bareId(r.id)));
  const missing = listedIds(tags).some((id) => !onSheet.has(id));
  useEffect(() => {
    if (!missing || loadNames === undefined) return undefined;
    let live = true;
    void loadNames(season).then((read) => {
      if (live && read !== null) setBoard(read);
    });
    return () => {
      live = false;
    };
  }, [missing, season]);
  const others = missingRows(tags, rows, board);
  const turn = (next: boolean): void => {
    storage?.setItem(KEY, next ? "on" : "off");
    setOn(next);
  };
  return { list: listOf(tags, rows, others), others, on, turn };
}

const has = (list: Listed): boolean => list.entries.length + list.unknown > 0;

export function MyListSwitch({ mine }: { readonly mine: MyListState }): JSX.Element | null {
  if (!has(mine.list)) return null;
  return (
    <label class="cs-mine-switch cs-noprint">
      <input
        type="checkbox"
        checked={mine.on}
        onChange={(e) => mine.turn(e.currentTarget.checked)}
      />
      Print my list
    </label>
  );
}

export function MyListBlock(props: {
  readonly mine: MyListState;
  readonly auction: boolean;
}): JSX.Element | null {
  const { list, on } = props.mine;
  if (!on || !has(list)) return null;
  return (
    <section class="cs-mine" data-two={list.entries.length > ONE_COLUMN || undefined}>
      <h3>My list</h3>
      <ol>
        {list.entries.map((entry, i) => (
          <li key={entry.id}>
            <span class="cs-mine-n">{i + 1}</span>
            <span class="cs-tick" aria-hidden="true" />
            <strong>
              <SheetName {...entry} />
            </strong>
            <small>
              {entryFacts(
                entry,
                props.auction,
                entry.price === null ? "" : priceText(entry.price, entry.bidUpTo),
              )}
            </small>
            {entry.note !== "" && <span class="cs-mine-note">{entry.note}</span>}
          </li>
        ))}
      </ol>
      {list.unknown > 0 && <p>{unknownWords(list.unknown)}</p>}
    </section>
  );
}
