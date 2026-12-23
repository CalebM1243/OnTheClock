/** The finder above the lists: position buttons and a name box. It only chooses which
 * rows the lists draw (see `core/finder.ts`); it never changes a rank or a number.
 *
 * The panel sits inside the draft page, so a key typed in the box must not reach the
 * page's own shortcuts (keydown, keypress and keyup stop at the box), and the box never
 * takes focus by itself. */
import type { JSX } from "preact";

import type { Position } from "../core/api.gen";
import { NO_FINDER, isFinding, type FinderState } from "../core/finder";

export interface FinderProps {
  readonly state: FinderState;
  readonly onChange: (state: FinderState) => void;
  /** The positions the list in front of the person has. */
  readonly positions: readonly Position[];
  /** Names the list it filters: "other options", "who lasts". */
  readonly what: string;
}

const stop = (event: Event): void => event.stopPropagation();

export function Finder({ state, onChange, positions, what }: FinderProps): JSX.Element {
  const onKeyDown = (event: KeyboardEvent): void => {
    event.stopPropagation();
    if (event.key === "Escape" && isFinding(state)) onChange(NO_FINDER);
  };
  return (
    <section class="otc-finder" aria-label={`Find a player in ${what}`}>
      <div class="otc-finder-top">
        <input
          class="otc-find-input"
          type="search"
          inputMode="search"
          enterKeyHint="search"
          autoComplete="off"
          autoCapitalize="off"
          spellcheck={false}
          maxLength={60}
          placeholder="Find a player"
          aria-label={`Find a player by name in ${what}`}
          value={state.query}
          onInput={(event) => {
            event.stopPropagation(); // the page hears no typing, not even that something changed
            onChange({ ...state, query: event.currentTarget.value });
          }}
          onKeyDown={onKeyDown}
          onKeyPress={stop}
          onKeyUp={stop}
        />
        {isFinding(state) ? (
          <button type="button" class="otc-btn otc-find-clear" onClick={() => onChange(NO_FINDER)}>
            Clear
          </button>
        ) : null}
      </div>
      {positions.length > 1 ? (
        <div class="otc-find-pos" role="group" aria-label="Position">
          <button
            type="button"
            class="otc-find-btn"
            aria-pressed={state.position === null ? "true" : "false"}
            onClick={() => onChange({ ...state, position: null })}
          >
            All
          </button>
          {positions.map((position) => (
            <button
              type="button"
              class="otc-find-btn"
              key={position}
              aria-pressed={state.position === position ? "true" : "false"}
              onClick={() => onChange({ ...state, position })}
            >
              {position}
            </button>
          ))}
        </div>
      ) : null}
    </section>
  );
}
