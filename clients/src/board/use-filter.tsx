/** The Board's filter in the list of tiers (issue #2116): the chip at the end of the position
 * row, its sheet, the line over the list and what to say when nothing passes. */
import type { FunctionComponent, JSX } from "preact";
import { useMemo, useRef, useState } from "preact/hooks";

import type { BoardOut, BoardPlayer, NoteOut } from "../core/api.gen";
import { EmptyState } from "../site/PageTitle";
import { useKept } from "../site/keep-choice";
import {
  clubsOf,
  countOn,
  filtered,
  foundWords,
  keptFilters,
  NO_FILTERS,
  type Filters,
} from "./filters";
import type { FilterSheetProps } from "./FilterSheet";
import { visible, type PositionFilter } from "./model";

export interface Filtering {
  /** The players of the position and the search who pass the filter. */
  readonly players: readonly BoardPlayer[];
  readonly on: boolean;
  /** Names the filter, so a changed one draws the list from its top. */
  readonly key: string;
  readonly chip: JSX.Element;
  readonly line: JSX.Element | null;
  /** Said instead of the list when the filter leaves nobody; null otherwise. */
  readonly nothing: JSX.Element | null;
}

interface Asked {
  readonly board: BoardOut;
  readonly notes: ReadonlyMap<string, NoteOut>;
  readonly position: PositionFilter;
  readonly query: string;
  /** The list is all rookies already. */
  readonly rookieList: boolean;
}

export function useFilter(asked: Asked): Filtering {
  const { board, position, query } = asked;
  const [filters, setFilters] = useKept("board.filters", keptFilters, NO_FILTERS);
  // Read at the next change, not as they change: a tag taken off under "My tags" must not
  // take its row from under the finger.
  const notes = useRef(asked.notes);
  notes.current = asked.notes;
  const searched = useMemo(() => visible(board.players, position, query), [board, position, query]);
  const players = useMemo(
    () =>
      filtered(searched, filters, {
        tagOf: (id) => notes.current.get(id)?.tag ?? null,
        days: board.adpDays,
      }),
    [searched, filters, board],
  );
  const count = countOn(filters);
  const rookies = !asked.rookieList && board.players.some((p) => p.rookie === true);
  const chip = (
    <FilterChip
      count={count}
      sheet={{
        filters,
        onFilters: setFilters,
        found: players.length,
        clubs: clubsOf(board.players),
        rookies,
        days: board.adpDays,
      }}
    />
  );
  const clear = (
    <button type="button" class="otb-link" onClick={() => setFilters(NO_FILTERS)}>
      Clear
    </button>
  );
  const on = count > 0;
  return {
    players,
    on,
    key: on ? JSON.stringify(filters) : "",
    chip,
    line:
      on && players.length > 0 ? (
        <p class="otb-count otb-filtered">
          {foundWords(players.length, filters)} {clear}
        </p>
      ) : null,
    // A search that finds nobody by itself has its own words.
    nothing:
      on && players.length === 0 && (query === "" || searched.length > 0) ? (
        <EmptyState>
          <p>
            {nothingWords(query, searched.length, filters)} {clear}
          </p>
        </EmptyState>
      ) : null,
  };
}

/** Whether it is the filter alone, or the filter on top of the search, that leaves nobody. */
export function nothingWords(query: string, searched: number, filters: Filters): string {
  const kind = filters.rookies ? "rookie" : "player";
  if (query === "") return `No ${kind} here passes the filter.`;
  return `“${query}” finds ${searched}, but the filter leaves ${searched === 1 ? "him" : "them"} out.`;
}

type Sheet = FunctionComponent<FilterSheetProps>;

function FilterChip(props: {
  readonly count: number;
  readonly sheet: Omit<FilterSheetProps, "onClose">;
}): JSX.Element {
  const [open, setOpen] = useState<{ readonly Sheet: Sheet } | null>(null);
  const [failed, setFailed] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const press = (): void => {
    setFailed(false);
    import("./FilterSheet").then(
      (m) => setOpen({ Sheet: m.FilterSheet }),
      () => setFailed(true),
    );
  };
  const close = (): void => {
    setOpen(null);
    // Safari gives a tapped button no focus, so the sheet can't hand it back by itself.
    button.current?.focus();
  };
  return (
    <>
      <button
        ref={button}
        type="button"
        class="otb-chip otb-filterchip"
        aria-haspopup="dialog"
        data-on={props.count > 0 ? "true" : undefined}
        onClick={press}
      >
        {props.count > 0 ? `Filter, ${props.count}` : "Filter"}
      </button>
      {failed && (
        <span class="otb-sr" role="alert">
          The filter didn't load. Try again.
        </span>
      )}
      {open !== null && <open.Sheet {...props.sheet} onClose={close} />}
    </>
  );
}
