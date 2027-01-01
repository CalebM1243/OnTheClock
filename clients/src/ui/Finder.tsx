/** The finder above the lists: position buttons and a name box. It only chooses which
 * rows the lists draw (see `core/finder.ts`); it never changes a rank or a number.
 *
 * The panel sits inside the draft page, so a key typed in the box must not reach the
 * page's own shortcuts (keydown, keypress and keyup stop at the box), and the box never
 * takes focus by itself. */
import type { JSX } from "preact";
import { useEffect, useLayoutEffect, useRef } from "preact/hooks";

import type { Position } from "../core/api.gen";
import { NO_FINDER, isFinding, type FinderState } from "../core/finder";
import { focusIn } from "./MyTeam";
import { StarShape } from "./tags";

export interface FinderProps {
  readonly state: FinderState;
  readonly onChange: (state: FinderState) => void;
  /** The positions the list in front of the person has. */
  readonly positions: readonly Position[];
  /** Names the list it filters: "other options", "who lasts". */
  readonly what: string;
  /** Put the cursor in the box as it appears: only when the person has just asked for
   * it (tapped Find). Never otherwise: the panel does not take focus by itself. */
  readonly focusOnOpen?: boolean;
  /** For the toggle's `aria-controls`. */
  readonly id?: string;
  /** Told when the box gains or loses the cursor, so that it is not taken away from
   * under the person (see `useFinder`). */
  readonly onFocusChange?: (has: boolean) => void;
  /** Given where no Find button is near: a way to close the box from here. */
  readonly onClose?: (() => void) | undefined;
  /** The person's own list as a filter beside the positions, where the list has one. */
  readonly mine?: MineFilter;
}

export interface MineFilter {
  readonly on: boolean;
  /** How many players the list holds, taken ones too. */
  readonly count: number;
  readonly onToggle: (on: boolean) => void;
}

/** The small "Find" button in a card's top row: the finder takes no room until it is
 * asked for, and a tap on it opens the box and moves the cursor there. */
export function FindToggle(props: {
  readonly expanded: boolean;
  readonly onToggle: () => void;
  readonly controls: string;
}): JSX.Element {
  return (
    <button
      type="button"
      class="otc-find-open"
      aria-expanded={props.expanded ? "true" : "false"}
      aria-controls={props.controls}
      aria-label="Find a player"
      onClick={props.onToggle}
    >
      <svg viewBox="0 0 16 16" width="13" height="13" aria-hidden="true" focusable="false">
        <circle cx="6.5" cy="6.5" r="4.5" fill="none" stroke="currentColor" stroke-width="1.8" />
        <path d="M10 10l4.5 4.5" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" />
      </svg>
      Find
    </button>
  );
}

const stop = (event: Event): void => event.stopPropagation();

/** "My list": pressed, the table under it holds only the person's own players. */
function MineButton({ mine }: { readonly mine: MineFilter }): JSX.Element {
  return (
    <button
      type="button"
      class="otc-find-btn otc-find-mine"
      aria-pressed={mine.on ? "true" : "false"}
      aria-label={mine.count === 0 ? "My list" : `My list, ${mine.count}`}
      onClick={() => mine.onToggle(!mine.on)}
    >
      <StarShape />
      {mine.count === 0 ? "My list" : mine.count}
    </button>
  );
}

function PositionButtons(props: {
  readonly state: FinderState;
  readonly onChange: (state: FinderState) => void;
  readonly positions: readonly Position[];
  readonly mine: MineFilter | undefined;
}): JSX.Element | null {
  const { state, onChange, positions, mine } = props;
  if (positions.length <= 1) {
    return mine === undefined ? null : (
      <div class="otc-find-pos">
        <MineButton mine={mine} />
      </div>
    );
  }
  return (
    <div class="otc-find-pos" role="group" aria-label="Position">
      {mine === undefined ? null : <MineButton mine={mine} />}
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
  );
}

/** The box goes with the button that closed it, or with Back: a keyboard that stood in it
 * goes to the "Find" button that opens it again. Where the box stays (an auction), a pressed
 * "Close" leaves it on the box's own part of the page. */
function useKeptPlace(id: string | undefined, closable: boolean) {
  const part = useRef<HTMLElement>(null);
  const closing = useRef(false);
  useLayoutEffect(() => {
    if (closing.current && !closable) part.current?.focus({ preventScroll: true });
    closing.current = false;
  }, [closable]);
  useLayoutEffect(
    () => () => {
      const gone = part.current;
      if (gone === null || id === undefined || !focusIn(gone)) return;
      const root = gone.getRootNode() as Document | ShadowRoot;
      root.querySelector<HTMLElement>(`[aria-controls="${id}"]`)?.focus({ preventScroll: true });
    },
    [id],
  );
  return { part, closing };
}

/** The buttons beside the box: "Clear" with something to clear, "Close" where asked for. */
function Ways(props: {
  readonly clear: ((byKeyboard: boolean) => void) | null;
  readonly onClose: (() => void) | undefined;
  readonly closing: { current: boolean };
}): JSX.Element {
  const { clear, onClose, closing } = props;
  return (
    <>
      {clear === null ? null : (
        <button
          type="button"
          class="otc-btn otc-find-clear"
          onClick={(event) => clear(event.detail === 0)}
        >
          Clear
        </button>
      )}
      {onClose === undefined ? null : (
        <button
          type="button"
          class="otc-btn otc-find-clear"
          onClick={() => {
            closing.current = true;
            onClose();
          }}
        >
          Close
        </button>
      )}
    </>
  );
}

export function Finder({
  state,
  onChange,
  positions,
  what,
  focusOnOpen = false,
  id,
  onFocusChange,
  onClose,
  mine,
}: FinderProps): JSX.Element {
  const box = useRef<HTMLInputElement>(null);
  const { part, closing } = useKeptPlace(id, onClose !== undefined);
  useEffect(() => {
    if (focusOnOpen) box.current?.focus();
    // Gone from the page: it has no cursor any more.
    return () => onFocusChange?.(false);
    // Only as the box appears: a later render must not pull the cursor back.
  }, []);
  const onKeyDown = (event: KeyboardEvent): void => {
    event.stopPropagation();
    if (event.key === "Escape" && isFinding(state)) onChange(NO_FINDER);
  };
  return (
    <section
      ref={part}
      class="otc-finder"
      id={id}
      aria-label={`Find a player in ${what}`}
      tabIndex={-1}
    >
      <div class="otc-finder-top">
        <input
          ref={box}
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
          onFocus={() => onFocusChange?.(true)}
          onBlur={() => onFocusChange?.(false)}
          onKeyDown={onKeyDown}
          onKeyPress={stop}
          onKeyUp={stop}
        />
        <Ways
          clear={
            isFinding(state)
              ? (byKeyboard) => {
                  // A tap must not bring a phone's keyboard up.
                  if (byKeyboard) box.current?.focus();
                  onChange(NO_FINDER);
                }
              : null
          }
          onClose={onClose}
          closing={closing}
        />
      </div>
      <PositionButtons state={state} onChange={onChange} positions={positions} mine={mine} />
    </section>
  );
}
