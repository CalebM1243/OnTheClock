/**
 * The sheet behind the Board's "Filter" chip (issue #2116): each choice a real checkbox or
 * radio, taken up at once, so the count in the sheet says what the list will hold. Back
 * closes it (site/over-page.ts). Loaded with `import()` when the chip is first pressed.
 */
import type { JSX } from "preact";
import { useRef } from "preact/hooks";

import { browserTabHistory, type TabHistory } from "../league/tab-history";
import { showDialog, useOverPage, useSlide } from "../site/over-page";
import { SHEET_MOTION } from "../ui/leave";
import {
  countOn,
  foundWords,
  NO_FILTERS,
  type Filters,
  type Hurt,
  type TagChoice,
} from "./filters";
import { TAG_LABEL, TAGS } from "./model";

export interface FilterSheetProps {
  readonly filters: Filters;
  readonly onFilters: (filters: Filters) => void;
  /** How many players pass now, with the position and the search. */
  readonly found: number;
  readonly clubs: readonly string[];
  /** Null where the list has no rookie mark, or is all rookies. */
  readonly rookies: boolean;
  /** The span the average picks moved over; null: nothing moved yet, so not asked. */
  readonly days: number | null;
  readonly onClose: () => void;
}

export const FILTER_STYLES = `${SHEET_MOTION}
.otb-sheet { width: 100%; max-width: 420px; max-height: min(92vh, 92dvh); margin: auto auto 0; padding: var(--ot-space-3) var(--ot-space-4) 0; box-sizing: border-box; overflow: auto; overscroll-behavior: contain; border: 0; border-radius: var(--ot-radius-lg) var(--ot-radius-lg) 0 0; background: var(--ot-surface); color: var(--ot-text); animation: ot-sheet-in var(--ot-slow) cubic-bezier(.2,.7,.2,1); }
.otb-sheet::backdrop { background: rgb(0 0 0 / 65%); animation: ot-in var(--ot-slow) ease-out; }
.otb-sheet[data-leaving] { animation: ot-sheet-out .15s ease-in forwards; }
.otb-sheet[data-leaving]::backdrop { animation: ot-out .15s ease-in forwards; }
@media (max-width: 599px) { html:has(.otb-sheet[open]) { overflow: hidden; } .otb-sheet-head { touch-action: none; } }
@media (min-width: 600px) { .otb-sheet { margin: auto; border-radius: var(--ot-radius-lg); animation-name: ot-in; } .otb-sheet[data-leaving] { animation-name: ot-out; } }
.otb-sheet-head { position: sticky; top: calc(-1 * var(--ot-space-3)); z-index: 1; display: flex; align-items: center; justify-content: space-between; gap: var(--ot-space-3); margin: calc(-1 * var(--ot-space-3)) 0 0; padding: var(--ot-space-3) 0 0; background: var(--ot-surface); }
.otb-sheet-head h2 { margin: 0; font-family: var(--ot-font-head); font-size: var(--ot-text-lg); }
.otb-sheet fieldset { margin: var(--ot-space-3) 0 0; padding: 0; border: 0; display: flex; flex-wrap: wrap; gap: 0 var(--ot-space-4); }
.otb-sheet legend { padding: 0; font-weight: 700; font-size: var(--ot-text-sm); }
.otb-sheet label { display: flex; align-items: center; gap: var(--ot-space-2); min-height: 44px; }
.otb-sheet input { width: 22px; height: 22px; flex: none; margin: 0; }
.otb-sheet select { min-height: 44px; min-width: 10em; max-width: 100%; margin-top: var(--ot-space-1); font-size: var(--ot-text-md); }
.otb-sheet-foot { position: sticky; bottom: 0; display: flex; gap: var(--ot-space-2); margin-top: var(--ot-space-3); padding: var(--ot-space-3) 0 max(var(--ot-space-4), env(safe-area-inset-bottom, 0px)); background: var(--ot-surface); }
.otb-sheet-foot .ot-btn:last-child { flex: 1; }
`;

const HURT: readonly (readonly [Hurt, string])[] = [
  ["any", "Show"],
  ["hide", "Hide"],
  ["only", "Only"],
];

function Check(props: {
  readonly label: string;
  readonly checked: boolean;
  readonly onChange: (checked: boolean) => void;
}): JSX.Element {
  return (
    <label>
      <input
        type="checkbox"
        checked={props.checked}
        onChange={(e) => props.onChange(e.currentTarget.checked)}
      />
      {props.label}
    </label>
  );
}

function Questions(props: FilterSheetProps): JSX.Element {
  const { filters, onFilters, days } = props;
  const set = (change: Partial<Filters>): void => onFilters({ ...filters, ...change });
  const tag = (choice: TagChoice, on: boolean): void =>
    set({ tags: on ? [...filters.tags, choice] : filters.tags.filter((t) => t !== choice) });
  return (
    <>
      {props.rookies && (
        <fieldset>
          <legend>Rookies</legend>
          <Check
            label="Rookies only"
            checked={filters.rookies}
            onChange={(on) => set({ rookies: on })}
          />
        </fieldset>
      )}
      <fieldset>
        <legend>Club</legend>
        <select
          aria-label="Club"
          value={filters.club}
          onChange={(e) => set({ club: e.currentTarget.value })}
        >
          <option value="">Every club</option>
          {props.clubs.map((club) => (
            <option key={club} value={club}>
              {club}
            </option>
          ))}
        </select>
      </fieldset>
      <fieldset>
        <legend>My tags</legend>
        {([...TAGS, "none"] as const).map((choice) => (
          <Check
            key={choice}
            label={choice === "none" ? "No tag" : TAG_LABEL[choice]}
            checked={filters.tags.includes(choice)}
            onChange={(on) => tag(choice, on)}
          />
        ))}
      </fieldset>
      <fieldset>
        <legend>Hurt players</legend>
        {HURT.map(([value, label]) => (
          <label key={value}>
            <input
              type="radio"
              name="otb-hurt"
              checked={filters.hurt === value}
              onChange={() => set({ hurt: value })}
            />
            {label}
          </label>
        ))}
      </fieldset>
      {days !== null && (
        <fieldset>
          <legend>
            Average pick, last {days} day{days === 1 ? "" : "s"}
          </legend>
          <Check label="Moving up" checked={filters.up} onChange={(on) => set({ up: on })} />
          <Check label="Moving down" checked={filters.down} onChange={(on) => set({ down: on })} />
        </fieldset>
      )}
    </>
  );
}

/** Whether a tap landed beside the sheet: its own padding is the dialog too. */
function beside(box: HTMLElement | null, event: MouseEvent): boolean {
  if (box === null || event.target !== box) return false;
  const { top, bottom, left, right } = box.getBoundingClientRect();
  const { clientX: x, clientY: y } = event;
  return x < left || x > right || y < top || y > bottom;
}

export function FilterSheet(props: FilterSheetProps): JSX.Element {
  const history = useRef<TabHistory | null>(null);
  history.current ??= browserTabHistory(window);
  const { box, close } = useOverPage({
    tabHistory: history.current,
    from: null,
    show: showDialog,
    onClose: props.onClose,
  });
  const slide = useSlide(box, () => close());
  const { found, filters } = props;
  return (
    <dialog
      ref={box}
      class="otb-sheet"
      aria-labelledby="otb-sheet-title"
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      onClick={(e) => {
        if (beside(box.current, e)) close();
      }}
    >
      <style>{FILTER_STYLES}</style>
      <div class="otb-sheet-head" {...slide}>
        <h2 id="otb-sheet-title">Filter players</h2>
        <button type="button" class="ot-btn" onClick={() => close()}>
          Close
        </button>
      </div>
      <Questions {...props} />
      <p class="ot-sr" role="status">
        {foundWords(found, filters)}
      </p>
      <div class="otb-sheet-foot">
        <button
          type="button"
          class="ot-btn"
          disabled={countOn(filters) === 0}
          onClick={() => props.onFilters(NO_FILTERS)}
        >
          Clear
        </button>
        <button type="button" class="ot-btn" data-kind="primary" onClick={() => close()}>
          Show {foundWords(found, filters).slice(0, -1)}
        </button>
      </div>
    </dialog>
  );
}
