/**
 * The frame the Board's two sheets share (Compare, Paste your own rankings): from the bottom
 * of a phone, a panel on a laptop; Back, Escape, the cross or a tap beside it closes it. And
 * the search over the Board's own list that both use. Loaded with the sheets, not the page.
 */
import type { ComponentChildren, JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { BoardPlayer } from "../core/api.gen";
import { browserTabHistory, type TabHistory } from "../league/tab-history";
import { Icon } from "../site/Icon";
import { showDialog, useOverPage, useSlide } from "../site/over-page";
import { SHEET_MOTION } from "../ui/leave";
import { visible } from "./model";

/** The most names offered by one search. */
const OFFERED = 6;

/** Whether a tap landed beside the sheet: its own padding is the dialog too. */
function beside(box: HTMLElement | null, event: MouseEvent): boolean {
  if (box === null || event.target !== box) return false;
  const { top, bottom, left, right } = box.getBoundingClientRect();
  const { clientX: x, clientY: y } = event;
  return x < left || x > right || y < top || y > bottom;
}

export function Sheet(props: {
  readonly title: string;
  /** Its own class, and the start of its title's id. */
  readonly name: string;
  /** That sheet's own styles. */
  readonly css: string;
  /** What had the focus, which gets it back. */
  readonly from: HTMLElement | null;
  readonly onClose: () => void;
  /** What it was opened over has gone: close. */
  readonly stale?: boolean;
  readonly tabHistory?: TabHistory | undefined;
  readonly children: ComponentChildren;
}): JSX.Element {
  const own = useRef<TabHistory | undefined>(undefined);
  own.current ??= props.tabHistory ?? browserTabHistory(window);
  const { box, close } = useOverPage({
    tabHistory: own.current,
    from: props.from,
    onClose: props.onClose,
    show: showDialog,
  });
  const slide = useSlide(box, () => close());
  useEffect(() => {
    if (props.stale) close();
  }, [props.stale]);
  return (
    <dialog
      ref={box}
      class={`otb-sheet ${props.name}`}
      aria-labelledby={`${props.name}-title`}
      onCancel={(event) => {
        event.preventDefault();
        close();
      }}
      onClick={(event) => {
        if (beside(box.current, event)) close();
      }}
    >
      <style>{SHEET_CSS + props.css}</style>
      <div class="otb-sheet-head" {...slide}>
        <h2 id={`${props.name}-title`}>{props.title}</h2>
        <button type="button" class="otb-sheet-close" aria-label="Close" onClick={() => close()}>
          <Icon name="x" />
        </button>
      </div>
      <div class="otb-sheet-body">{props.children}</div>
    </dialog>
  );
}

export function PlayerSearch(props: {
  readonly id: string;
  readonly players: readonly BoardPlayer[];
  readonly taken: ReadonlySet<string>;
  readonly label: string;
  readonly onPick: (playerId: string) => void;
  /** The button beside the field: its word and what it does. */
  readonly other: string;
  readonly onOther: () => void;
  readonly focus?: boolean;
}): JSX.Element {
  const [query, setQuery] = useState("");
  const field = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (props.focus) field.current?.focus();
  }, []);
  const found =
    query.trim() === ""
      ? []
      : visible(props.players, "all", query)
          .filter((p) => !props.taken.has(p.playerId))
          .slice(0, OFFERED);
  return (
    <div class="otb-find">
      <label for={props.id}>{props.label}</label>
      <div>
        <input
          ref={field}
          id={props.id}
          type="search"
          autoComplete="off"
          spellcheck={false}
          maxLength={80}
          placeholder="A player or team"
          value={query}
          onInput={(event) => setQuery(event.currentTarget.value)}
        />
        <button type="button" class="ot-btn" onClick={props.onOther}>
          {props.other}
        </button>
      </div>
      <PlayerChoices players={found} name="Players found" onPick={props.onPick} />
      <p class="ot-sr" role="status">
        {query.trim() === "" ? "" : `${found.length} found`}
      </p>
    </div>
  );
}

export function PlayerChoices(props: {
  readonly players: readonly BoardPlayer[];
  readonly name: string;
  readonly onPick: (playerId: string) => void;
}): JSX.Element {
  return (
    <ul class="otb-choices" aria-label={props.name}>
      {props.players.map((p) => (
        <li key={p.playerId}>
          <button type="button" onClick={() => props.onPick(p.playerId)}>
            <strong>{p.name}</strong> <span>{[p.position, p.team].join(" · ")}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}

const SHEET_CSS = `${SHEET_MOTION}
@media (max-width: 699px) { html:has(dialog.otb-sheet[open]) { overflow: hidden; } }
.otb-sheet { position: fixed; inset: auto 0 0; width: 100%; max-width: none; max-height: min(88vh, 88dvh); margin: 0; padding: 0; box-sizing: border-box; border: 0; overflow: auto; overscroll-behavior: contain; border-radius: var(--ot-radius-lg) var(--ot-radius-lg) 0 0; background: var(--ot-surface); color: var(--ot-text); font-family: var(--ot-font); font-size: var(--ot-text-base); line-height: 1.45; animation: ot-sheet-in var(--ot-slow) cubic-bezier(.2,.7,.2,1); }
@media (min-width: 700px) { .otb-sheet { inset: 0; width: 34rem; max-width: calc(100vw - 32px); height: fit-content; margin: auto; border-radius: var(--ot-radius-lg); } }
.otb-sheet::backdrop { background: rgb(0 0 0 / .55); animation: ot-in var(--ot-slow) ease-out; }
.otb-sheet[data-leaving] { animation: ot-sheet-out .15s ease-in forwards; }
.otb-sheet[data-leaving]::backdrop { animation: ot-out .15s ease-in forwards; }
.otb-sheet :is(h2, h3, p) { margin: 0; }
.otb-sheet :is(button, input, textarea, summary):focus-visible { outline: 2px solid var(--ot-focus); outline-offset: 2px; }
.otb-sheet-head { display: flex; align-items: center; justify-content: space-between; gap: var(--ot-space-2); padding: var(--ot-space-3) var(--ot-space-3) 0 var(--ot-space-4); touch-action: none; }
.otb-sheet-head h2 { min-width: 0; font-family: var(--ot-font-head); font-size: var(--ot-text-xl); }
.otb-sheet-close { flex: none; display: grid; place-items: center; width: var(--ot-control); height: var(--ot-control); padding: 0; border: 0; border-radius: 50%; background: none; color: var(--ot-text); cursor: pointer; }
.otb-sheet-close svg { width: 22px; height: 22px; }
.otb-sheet-body { display: flex; flex-direction: column; gap: var(--ot-space-3); padding: var(--ot-space-3) var(--ot-space-4) max(var(--ot-space-5), env(safe-area-inset-bottom)); }
.otb-find { display: flex; flex-direction: column; gap: var(--ot-space-2); }
.otb-find > div { display: flex; flex-wrap: wrap; gap: var(--ot-space-2); }
.otb-find input { flex: 1 1 10em; min-width: 0; min-height: var(--ot-control); padding: 0 var(--ot-space-2); border: 1px solid var(--ot-field); border-radius: var(--ot-radius-md); background: var(--ot-bg); color: var(--ot-text); font-size: var(--ot-text-lg); }
.otb-choices { list-style: none; margin: 0; padding: 0; }
.otb-choices li button { width: 100%; min-height: var(--ot-control); padding: var(--ot-space-2) 0; border: 0; border-bottom: 1px solid var(--ot-line); background: none; color: inherit; font: inherit; text-align: left; cursor: pointer; }
.otb-choices li span { color: var(--ot-muted); font-size: var(--ot-text-sm); }
`;
