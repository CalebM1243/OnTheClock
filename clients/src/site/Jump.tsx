/**
 * Site search: a box over the page that takes you anywhere, or to any player in your league,
 * by typing a few letters
 * (Ctrl or Cmd with K, "/" or the menu's Search button; site/jump-open.ts loads this file
 * the first time). Arrow keys move, Enter goes, Escape closes. It leaves the way it came.
 */
import { render, type JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import { Icon } from "./Icon";
import { groups, latelyPlaces, type Group, type Place } from "./jump-list";
import { forgetLately, lately, pageHere } from "./lately-opened";
import { setChoice } from "./theme";
import { leave } from "../ui/leave";

export const JUMP_CSS = `
.ot-jump { width: min(560px, calc(100vw - 32px)); max-height: min(520px, calc(100dvh - 96px)); margin: 72px auto auto; padding: 0; border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-lg, 16px); background: var(--ot-surface); color: var(--ot-text); box-shadow: 0 24px 64px rgb(0 0 0 / 0.45); overflow: hidden; }
.ot-jump[open] { display: flex; flex-direction: column; animation: ot-jump-in 200ms cubic-bezier(.2,.8,.2,1); }
.ot-jump::backdrop { background: rgb(0 0 0 / 0.5); animation: ot-in 200ms ease-out; }
.ot-jump[data-leaving] { animation: ot-jump-out 150ms ease-in forwards; }
.ot-jump[data-leaving]::backdrop { animation: ot-out 150ms ease-in forwards; }
@keyframes ot-jump-in { from { opacity: 0; transform: translateY(-8px) scale(.98); } }
@keyframes ot-jump-out { to { opacity: 0; transform: translateY(-8px) scale(.98); } }
@keyframes ot-out { to { opacity: 0; } }
@supports ((-webkit-backdrop-filter: blur(1px)) or (backdrop-filter: blur(1px))) {
  .ot-jump::backdrop { background: rgb(0 0 0 / 0.35); -webkit-backdrop-filter: blur(6px); backdrop-filter: blur(6px); }
}
.ot-jump-ask { display: flex; align-items: center; gap: 12px; padding: 0 16px; border-bottom: 1px solid var(--ot-line); color: var(--ot-muted); }
.ot-jump-ask input { flex: 1; min-width: 0; height: 56px; border: 0; outline: 0; background: transparent; color: var(--ot-text); font: inherit; font-size: var(--ot-text-lg); }
.ot-jump-ask input::placeholder { color: var(--ot-muted); }
.ot-jump-ask kbd, .ot-jump-foot kbd { padding: 2px 6px; border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-sm); font: inherit; font-size: var(--ot-text-xs); color: var(--ot-muted); }
.ot-jump-list { margin: 0; padding: 8px; list-style: none; overflow-y: auto; overscroll-behavior: contain; }
.ot-jump-list li { display: flex; align-items: center; gap: 12px; min-height: 44px; padding: 0 12px; border-radius: var(--ot-radius-md); color: var(--ot-text-2); cursor: pointer; scroll-margin: 8px; }
.ot-jump-list li[aria-selected="true"] { background: var(--ot-raised); color: var(--ot-text); box-shadow: inset 3px 0 0 var(--ot-accent-mark); }
.ot-jump-list li b { flex: 1; min-width: 0; font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.ot-jump-list li span { font-size: var(--ot-text-sm); color: var(--ot-muted); white-space: nowrap; }
.ot-jump-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin: 0; padding: 8px 20px 0; font-size: var(--ot-text-xs); font-weight: 600; color: var(--ot-muted); }
.ot-jump-head button { min-height: 32px; padding: 0 10px; border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-pill); background: transparent; color: var(--ot-text); font: inherit; cursor: pointer; }
.ot-jump-list ul { margin: 0; padding: 0; list-style: none; }
.ot-jump-list > li { display: block; min-height: 0; padding: 0; cursor: auto; }
.ot-jump-list p { margin: 0; padding: 8px 12px 4px; font-size: var(--ot-text-xs); font-weight: 600; color: var(--ot-muted); }
.ot-jump-none { margin: 0; padding: 24px 20px; color: var(--ot-text-2); }
.ot-jump-foot { display: flex; gap: 16px; margin: 0; padding: 10px 16px; border-top: 1px solid var(--ot-line); font-size: var(--ot-text-xs); color: var(--ot-muted); }
@media (max-width: 720px) { .ot-jump { margin-top: 12px; max-height: calc(100dvh - 24px); } .ot-jump-foot { display: none; } }
@media (pointer: coarse) { .ot-jump-foot { display: none; } }
@media (prefers-reduced-motion: reduce) { .ot-jump, .ot-jump::backdrop { animation: none !important; } }
@media (forced-colors: active) { .ot-jump-list li[aria-selected="true"] { background: Highlight; color: HighlightText; forced-color-adjust: none; } .ot-jump-list li[aria-selected="true"] span { color: inherit; } }
@media print { .ot-jump { display: none !important; } }
`;

/** Go to a place: its address, or what it does here. */
function take(place: Place): void {
  if (place.act !== undefined) setChoice(place.act);
  else if (place.href !== undefined) location.assign(place.href);
}

/** The key's move through a list `count` long from `at`; null for any other key. */
export function moved(key: string, at: number, count: number): number | null {
  if (count === 0) return null;
  if (key === "ArrowDown") return (at + 1) % count;
  if (key === "ArrowUp") return (at - 1 + count) % count;
  if (key === "Home") return 0;
  if (key === "End") return count - 1;
  return null;
}

function Row(props: {
  readonly place: Place;
  readonly at: number;
  readonly marked: boolean;
  readonly onMark: () => void;
  readonly onTake: () => void;
}): JSX.Element {
  const { place } = props;
  return (
    <li
      id={`ot-jump-${props.at}`}
      role="option"
      aria-selected={props.marked}
      onPointerMove={props.onMark}
      onClick={props.onTake}
    >
      <Icon name={place.icon} size={18} />
      <b>{place.label}</b>
      <span>{place.where}</span>
    </li>
  );
}

/** The line that is typed in: a combo box that names the marked row to screen readers. */
function Ask(props: {
  readonly typed: string;
  readonly marked: string | undefined;
  readonly onTyped: (text: string) => void;
  readonly onKey: (event: KeyboardEvent) => void;
}): JSX.Element {
  return (
    <label class="ot-jump-ask">
      <Icon name="search" size={20} />
      <input
        type="text"
        role="combobox"
        aria-expanded="true"
        aria-controls="ot-jump-list"
        aria-activedescendant={props.marked}
        aria-label="Where to?"
        placeholder="A page or a player"
        autocomplete="off"
        spellcheck={false}
        enterkeyhint="go"
        value={props.typed}
        onInput={(event) => props.onTyped(event.currentTarget.value)}
        onKeyDown={props.onKey}
      />
      <kbd>Esc</kbd>
    </label>
  );
}

/** The listbox. Its sections are groups, named for screen readers; the first one's name is
 * drawn above the list, beside "Clear". */
function List(props: {
  readonly shown: readonly Group[];
  readonly at: number;
  readonly onMark: (at: number) => void;
  readonly onTake: (place: Place) => void;
}): JSX.Element {
  let next = 0;
  return (
    <ul id="ot-jump-list" class="ot-jump-list" role="listbox" aria-label="Places">
      {props.shown.map((group, g) => (
        <li key={group.title ?? "all"} role="presentation">
          {g > 0 && <p aria-hidden="true">{group.title}</p>}
          <ul role="group" aria-label={group.title ?? "Results"}>
            {group.places.map((place) => {
              const index = next++;
              return (
                <Row
                  key={place.label}
                  place={place}
                  at={index}
                  marked={index === props.at}
                  onMark={() => props.onMark(index)}
                  onTake={() => props.onTake(place)}
                />
              );
            })}
          </ul>
        </li>
      ))}
    </ul>
  );
}

/** What was opened lately, read once as the box opens so nothing moves afterwards. */
function useOpened() {
  const [opened, setOpened] = useState(() => latelyPlaces(lately(), pageHere()));
  const forget = (): void => {
    forgetLately();
    setOpened(latelyPlaces(lately(), pageHere()));
  };
  return { opened, forget };
}

/** The first section's name, with the way to forget what is kept. */
function Heading(props: { readonly title: string; readonly onClear: () => void }): JSX.Element {
  return (
    <p class="ot-jump-head">
      {props.title}
      <button type="button" onClick={props.onClear} aria-label="Clear what you opened">
        Clear
      </button>
    </p>
  );
}

/** How to get about, for a keyboard. */
function Keys(): JSX.Element {
  return (
    <p class="ot-jump-foot" aria-hidden="true">
      <span>
        <kbd>↑</kbd> <kbd>↓</kbd> to move
      </span>
      <span>
        <kbd>Enter</kbd> to go
      </span>
    </p>
  );
}

export function Jump(props: { readonly onGone: () => void }): JSX.Element {
  const box = useRef<HTMLDialogElement>(null);
  const [typed, setTyped] = useState("");
  const [at, setAt] = useState(0);
  const { opened, forget } = useOpened();
  // Set once the server has said it grades pasted drafts (account-probe.ts). A mark on the
  // page, so search doesn't carry the probe's code.
  const shown = groups(typed, opened, document.documentElement.dataset.grades === "true");
  const found = shown.flatMap((group) => group.places);
  const title = shown[0]?.title ?? null;
  const close = (): void => leave(box.current, props.onGone);
  const go = (place: Place | undefined): void => {
    if (place === undefined) return;
    close();
    take(place);
  };
  useEffect(() => {
    if (box.current?.open === false) box.current.showModal();
  }, []);
  useEffect(() => {
    box.current?.querySelector(`#ot-jump-${at}`)?.scrollIntoView?.({ block: "nearest" });
  }, [at]);
  const clear = (): void => {
    forget();
    setAt(0);
    box.current?.querySelector("input")?.focus();
  };
  const onKey = (event: KeyboardEvent): void => {
    const next = moved(event.key, at, found.length);
    if (next !== null) {
      event.preventDefault();
      setAt(next);
    } else if (event.key === "Enter") {
      event.preventDefault();
      go(found[at]);
    }
  };
  return (
    <dialog
      ref={box}
      class="ot-jump"
      aria-label="Search Handcuff"
      onCancel={(event) => {
        event.preventDefault();
        close();
      }}
      onClick={(event) => {
        if (event.target === box.current) close(); // the shade around the box
      }}
    >
      <style>{JUMP_CSS}</style>
      <Ask
        typed={typed}
        marked={found.length > 0 ? `ot-jump-${at}` : undefined}
        onTyped={(text) => {
          setTyped(text);
          setAt(0);
        }}
        onKey={onKey}
      />
      {title !== null && <Heading title={title} onClear={clear} />}
      {found.length === 0 ? (
        <p class="ot-jump-none" role="status">
          Nothing by that name. Try a page, like Lineup, or a player's name.
        </p>
      ) : (
        <List shown={shown} at={at} onMark={setAt} onTake={go} />
      )}
      <Keys />
    </dialog>
  );
}

/** Opens the box over the page; a second call while it is open does nothing. */
export function showJump(doc: Document = document): void {
  if (doc.querySelector(".ot-jump") !== null) return;
  const host = doc.createElement("div");
  doc.body.append(host);
  const back = doc.activeElement instanceof HTMLElement ? doc.activeElement : null;
  const gone = (): void => {
    render(null, host);
    host.remove();
    back?.focus();
  };
  render(<Jump onGone={gone} />, host);
}
