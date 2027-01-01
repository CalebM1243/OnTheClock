/**
 * Site search: a box over the page that takes you anywhere, or to any player in your league,
 * by typing a few letters
 * (Ctrl or Cmd with K, "/" or the menu's Search button; site/jump-open.ts loads this file
 * the first time). Arrow keys move, Enter goes, Escape closes. It leaves the way it came.
 */
import { render, type ComponentChildren, type JSX, type RefObject } from "preact";
import { useEffect, useMemo, useRef, useState } from "preact/hooks";

import { browserStore } from "./browser-store";
import { Icon } from "./Icon";
import type { Place } from "./jump-list";
import { questionKey, readQuestion } from "./ask";
import type { AskPlace, Told } from "./answer-parts";
import { nameFinder } from "./find-names";
import { playersFor, rowsFor, type Row as Item } from "./jump-players";
import { loadNames } from "./load-names";
import { forgetOpened, openedLately, type Opened } from "./lately";
import { newPages } from "./new-pages";
import { forgetPages, pageHere, pagesLately } from "./lately-pages";
import { pins } from "./pinned";
import { setChoice } from "./theme";
import { leave } from "../ui/leave";
import { PHONE, SITE_ALL } from "../ui/SiteNav";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { PlayerPic } from "../ui/PlayerPic";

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
.ot-jump-close { display: none; }
/* No Esc key to press on a phone. */
@media (pointer: coarse) {
  .ot-jump-ask kbd { display: none; }
  .ot-jump-close { flex: none; display: inline-flex; align-items: center; justify-content: center; width: 44px; height: 44px; margin-right: -12px; border: 0; border-radius: var(--ot-radius-sm); background: transparent; color: var(--ot-text-2); cursor: pointer; }
}
.ot-jump-asks { flex: none; display: flex; flex-wrap: wrap; gap: 8px; padding: 12px 16px; border-bottom: 1px solid var(--ot-line); }
.ot-jump-asks button { min-height: 44px; padding: 0 14px; border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-pill, 999px); background: transparent; color: var(--ot-text); font: inherit; font-size: var(--ot-text-sm); cursor: pointer; }
.ot-jump-asks button:hover { background: var(--ot-btn-hover); }
.ot-jump-asks button:focus-visible { outline: 2px solid var(--ot-focus, #9cc4ff); outline-offset: 2px; }
.ot-jump-all { display: none; }
@media ${PHONE} {
  .ot-jump-all { display: flex; flex: none; flex-wrap: wrap; align-items: center; gap: 0 12px; overflow-wrap: anywhere; min-height: 52px; padding: 4px 20px; border-bottom: 1px solid var(--ot-line); color: var(--ot-text); text-decoration: none; }
  .ot-jump-all b { font-weight: 600; }
  .ot-jump-all span { flex: 1 1 8em; min-width: 0; font-size: var(--ot-text-sm); color: var(--ot-muted); }
  .ot-jump-all:focus-visible { outline: 2px solid var(--ot-focus, #9cc4ff); outline-offset: -2px; }
}
.ot-jump-list { margin: 0; padding: 8px; list-style: none; overflow-y: auto; overscroll-behavior: contain; }
.ot-jump-list li { display: flex; align-items: center; gap: 12px; min-height: 44px; padding: 0 12px; border-radius: var(--ot-radius-md); color: var(--ot-text-2); cursor: pointer; scroll-margin: 8px; }
.ot-jump-list li[aria-selected="true"] { background: var(--ot-raised); color: var(--ot-text); box-shadow: inset 3px 0 0 var(--ot-accent-mark); }
.ot-jump-list li b { flex: 1; min-width: 0; font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.ot-jump-list li em { font-style: normal; font-size: var(--ot-text-xs); font-weight: 700; padding: 0 6px; border: 1px solid currentColor; border-radius: var(--ot-radius-pill, 999px); }
.ot-jump-list li span { font-size: var(--ot-text-sm); color: var(--ot-muted); white-space: nowrap; }
.ot-jump-list li.ot-jump-head { min-height: 0; padding: 12px 12px 4px; font-size: var(--ot-text-xs); font-weight: 600; color: var(--ot-muted); cursor: default; }
.ot-jump-said { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
.ot-jump-none { margin: 0; padding: 24px 20px; color: var(--ot-text-2); }
.ot-jump-foot { display: flex; gap: 16px; margin: 0; padding: 10px 16px; border-top: 1px solid var(--ot-line); font-size: var(--ot-text-xs); color: var(--ot-muted); }
@media (max-width: 720px) { .ot-jump { margin-top: 12px; max-height: calc(100dvh - 24px); } .ot-jump-foot { display: none; } }
@media (pointer: coarse) { .ot-jump-foot { display: none; } }
@media (prefers-reduced-motion: reduce) { .ot-jump, .ot-jump::backdrop { animation: none !important; } }
@media (forced-colors: active) { .ot-jump-list li[aria-selected="true"] { background: Highlight; color: HighlightText; forced-color-adjust: none; } .ot-jump-list li[aria-selected="true"] span { color: inherit; } }
@media print { .ot-jump { display: none !important; } }
`;

/** This tab's own store; the page's where the browser has none. */
function tabStore(): AskPlace["tab"] {
  try {
    return window.sessionStorage;
  } catch {
    return browserStore();
  }
}

/** An address of the page that is open changes only what is after its `#`: a page that has
 * drawn that part already is read again, so it takes what was filled in. */
function goTo({ href, again }: Told["go"]): void {
  const next = new URL(href, location.href);
  const here = next.pathname === location.pathname && next.search === location.search;
  location.assign(href);
  if (here && again === true) location.reload();
}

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

/** What the box is called when it lists players only (site/FindPlayer.tsx). */
const FIND_PLAYER = "Find a player";
const ANYTHING = {
  name: "Search Handcuff",
  label: "Search or ask",
  none: "Nothing by that name. Try a page, like Lineup, or a player's name.",
};

/** Worked out when search is first opened, which is when this file loads. */
const FRESH = newPages(new Date());

function Row(props: {
  readonly item: Item;
  readonly at: number;
  readonly marked: boolean;
  readonly onMark: () => void;
  readonly onTake: () => void;
}): JSX.Element {
  const { item } = props;
  return (
    <>
      {item.head !== undefined && (
        <li class="ot-jump-head" role="presentation" aria-hidden="true">
          {item.head}
        </li>
      )}
      <li
        id={`ot-jump-${props.at}`}
        role="option"
        aria-selected={props.marked}
        onPointerMove={props.onMark}
        onClick={props.onTake}
      >
        {item.face === undefined ? (
          <Icon name={item.icon} size={18} />
        ) : (
          <PlayerPic player={item.face.player} source={item.face.source} size="s" />
        )}
        <b>{item.label}</b>
        {FRESH.has(item.href ?? "") && <em>New</em>}
        <span>{item.where}</span>
      </li>
    </>
  );
}

/** The players search can find: what was opened lately, and the list of names once read. */
function usePlayers() {
  const [lately, setLately] = useState(() => openedLately(browserStore()));
  const [pages, setPages] = useState(() => pagesLately());
  const [pinned] = useState(() => pins(browserStore()));
  const [find, setFind] = useState<ReturnType<typeof nameFinder> | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let live = true;
    void loadNames(browserStore()).then((rows) => {
      if (!live) return;
      if (rows === null) setFailed(true);
      else setFind(() => nameFinder(rows));
    });
    return () => {
      live = false;
    };
  }, []);
  const clear = (): void => {
    forgetOpened(browserStore());
    forgetPages();
    setLately([]);
    setPages([]);
  };
  return { lately, pages, pinned, here: pageHere(), find, failed, clear };
}

/** Said to a screen reader when the number found changes, not at each letter. */
function Said(props: { readonly rows: readonly Item[]; readonly typed: string }): JSX.Element {
  const players = props.rows.filter((row) => row.face !== undefined).length;
  const found = props.typed.trim() !== "" && players > 0;
  return (
    <p class="ot-jump-said" role="status">
      {found ? `${players} ${players === 1 ? "player" : "players"} found` : ""}
    </p>
  );
}

/** A phone's way to the list of every page (the menu has it on a laptop), over the rows
 * while nothing is typed. Not one of them: the arrow keys and Enter pass it by. */
function AllPages(props: { readonly onTake: () => void }): JSX.Element | null {
  if (location.pathname === SITE_ALL.href) return null;
  return (
    <a class="ot-jump-all" href={SITE_ALL.href} onClick={props.onTake}>
      <b>{SITE_ALL.label}</b>
      <span>Every page in one place</span>
      <Icon name="chevron-right" size={18} />
    </a>
  );
}

/** Up to three questions about the person's own team, while nothing is typed. */
function Examples(props: {
  readonly find: ReturnType<typeof nameFinder> | null;
  readonly onAsk: (text: string) => void;
}): JSX.Element | null {
  const { find } = props;
  const [asks, setAsks] = useState<readonly string[]>([]);
  useEffect(() => {
    if (find === null) return undefined;
    let live = true;
    void import("./ask-examples").then(
      ({ examples }) => live && setAsks(examples(placeHere(), find)),
      () => undefined,
    );
    return () => {
      live = false;
    };
  }, [find === null]);
  if (asks.length === 0) return null;
  return (
    <div class="ot-jump-asks" role="group" aria-label="Ask about your team">
      {asks.map((text) => (
        <button key={text} type="button" onClick={() => props.onAsk(text)}>
          {text}
        </button>
      ))}
    </div>
  );
}

/** What stands in place of the rows of "Find a player" when there are none. */
function noPlayer(typed: string, players: ReturnType<typeof usePlayers>): string {
  if (typed.trim() === "") return "Type a few letters of a name.";
  if (players.failed) return "The players didn't load. Check your internet and try again.";
  return players.find === null ? "Loading the players…" : "No player by that name.";
}

function List(props: {
  readonly rows: readonly Item[];
  /** Said when there are none. */
  readonly none: string;
  readonly at: number;
  readonly onMark: (at: number) => void;
  readonly onTake: (row: Item) => void;
}): JSX.Element {
  if (props.rows.length === 0) {
    return (
      <p class="ot-jump-none" role="status">
        {props.none}
      </p>
    );
  }
  return (
    <ul id="ot-jump-list" class="ot-jump-list" role="listbox" aria-label="Places and players">
      {props.rows.map((item, index) => (
        <Row
          key={`${item.href ?? item.label} ${item.label}`}
          item={item}
          at={index}
          marked={index === props.at}
          onMark={() => props.onMark(index)}
          onTake={() => props.onTake(item)}
        />
      ))}
    </ul>
  );
}

/** The line that is typed in: a combo box that names the marked row to screen readers. */
function Ask(props: {
  readonly label: string;
  readonly typed: string;
  readonly marked: string | undefined;
  readonly onTyped: (text: string) => void;
  readonly onKey: (event: KeyboardEvent) => void;
  readonly onClose: () => void;
}): JSX.Element {
  return (
    <div class="ot-jump-ask">
      <Icon name="search" size={20} />
      <input
        type="text"
        role="combobox"
        aria-expanded="true"
        aria-controls="ot-jump-list"
        aria-activedescendant={props.marked}
        aria-label={props.label}
        placeholder={props.label}
        autocomplete="off"
        spellcheck={false}
        enterkeyhint="go"
        value={props.typed}
        onInput={(event) => props.onTyped(event.currentTarget.value)}
        onKeyDown={props.onKey}
      />
      <kbd>Esc</kbd>
      <button type="button" class="ot-jump-close" aria-label="Close search" onClick={props.onClose}>
        <Icon name="x" size={20} />
      </button>
    </div>
  );
}

/** The answer's own code, asked for with the first question; null until it is here, and on
 * a page with no signal, which lists its results as ever. */
function useAnswerPart(wanted: boolean) {
  const [part, setPart] = useState<typeof import("./Answer") | null>(null);
  useEffect(() => {
    if (!wanted || part !== null) return;
    void import("./Answer").then(setPart, () => undefined);
  }, [wanted]);
  return part;
}

/** Where the answers are asked for, and what they read of this browser. */
const placeHere = (): AskPlace => ({
  store: browserStore(),
  tab: tabStore(),
  fetch: (input, init) => fetch(input, init),
  serverUrl: location.origin,
});

/** The question typed, its answer over the list, and what Enter does with it. */
function useAsking(
  typed: string,
  find: ReturnType<typeof nameFinder> | null,
  close: () => void,
  ask: (text: string) => void,
) {
  const asked = useMemo(
    () => (find === null ? null : readQuestion(typed, find)),
    [typed, find === null],
  );
  // The same question in other letters ("gibbs or bijan r") keeps its answer.
  const key = asked === null ? "" : questionKey(asked);
  const part = useAnswerPart(asked !== null);
  const [hurried, setHurried] = useState("");
  const [ready, setReady] = useState<{ readonly key: string; readonly go: Told["go"] } | null>(
    null,
  );
  const open = (go: Told["go"]): void => {
    go.before?.();
    close();
    goTo(go);
  };
  return {
    asked: asked !== null && part !== null,
    enter: (): void => {
      if (ready?.key === key) open(ready.go);
      else setHurried(key);
    },
    draw: (marked: boolean): JSX.Element | null =>
      asked === null || part === null ? null : (
        <part.Answer
          key={key}
          question={asked}
          place={placeHere()}
          now={hurried === key}
          marked={marked}
          onReady={(go) => setReady({ key, go })}
          onGo={open}
          onAsk={ask}
        />
      ),
  };
}

/** What the keys do, on a computer. */
const Keys = (): JSX.Element => (
  <p class="ot-jump-foot" aria-hidden="true">
    <span>
      <kbd>↑</kbd> <kbd>↓</kbd> to move
    </span>
    <span>
      <kbd>Enter</kbd> to go
    </span>
  </p>
);

/** What the box lists and says: every place and player, or players only. */
function useListed(typed: string, only: boolean) {
  const players = usePlayers();
  // Set once the server has said it grades pasted drafts (account-probe.ts). A mark on the
  // page, so search doesn't carry the probe's code.
  const grades = document.documentElement.dataset.grades === "true";
  const asked = { ...players, typed, grades, store: browserStore() };
  if (only) {
    const words = { name: FIND_PLAYER, label: FIND_PLAYER, none: noPlayer(typed, players) };
    // No questions here: they are asked with the names.
    return { players, found: playersFor(asked), find: null, words };
  }
  return { players, found: rowsFor(asked), find: players.find, words: ANYTHING };
}

/** The dialog, open from the start, and the way it closes: `then` runs once it is gone. */
function useBox(onGone: () => void) {
  const box = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (box.current?.open === false) box.current.showModal();
  }, []);
  const close = (then?: () => void): void =>
    leave(box.current, () => {
      onGone();
      then?.();
    });
  return { box, close };
}

function Box(props: {
  readonly box: RefObject<HTMLDialogElement | null>;
  readonly name: string;
  readonly onClose: () => void;
  readonly children: ComponentChildren;
}): JSX.Element {
  const { box, onClose } = props;
  return (
    <dialog
      ref={box}
      class="ot-jump"
      aria-label={props.name}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      onClick={(event) => {
        if (event.target === box.current) onClose(); // the shade around the box
      }}
    >
      <style>{PLAYER_PIC_CSS + JUMP_CSS}</style>
      {props.children}
    </dialog>
  );
}

export function Jump(props: {
  readonly onGone: () => void;
  /** Players only: the one chosen, told once the box has closed. */
  readonly onPlayer?: ((player: Opened) => void) | undefined;
}): JSX.Element {
  const { onPlayer } = props;
  const { box, close } = useBox(props.onGone);
  const [typed, setTyped] = useState("");
  const [marked, setAt] = useState(0);
  const { players, found, find, words } = useListed(typed, onPlayer !== undefined);
  const type = (text: string): void => {
    setTyped(text);
    setAt(0);
  };
  const ask = (text: string): void => {
    type(text);
    // The button that asked is gone with the answer it stood in.
    box.current?.querySelector("input")?.focus();
  };
  const asking = useAsking(typed, find, close, ask);
  // The answer stands before the first row: 0 is it, and the rows follow.
  const ahead = asking.asked ? 1 : 0;
  const at = marked - ahead;
  const go = (place: Item | undefined): void => {
    if (place === undefined) return;
    if (place.clear === true) {
      players.clear();
      setAt(0);
      return;
    }
    const player = place.face?.player;
    if (onPlayer !== undefined && player !== undefined) {
      close(() => onPlayer(player));
      return;
    }
    close();
    take(place);
  };
  useEffect(() => {
    box.current?.querySelector(`#ot-jump-${at}`)?.scrollIntoView?.({ block: "nearest" });
  }, [at]);
  const onKey = (event: KeyboardEvent): void => {
    const next = moved(event.key, marked, found.length + ahead);
    if (next !== null) {
      event.preventDefault();
      setAt(next);
    } else if (event.key === "Enter") {
      event.preventDefault();
      if (at < 0) asking.enter();
      else go(found[at]);
    }
  };
  return (
    <Box box={box} name={words.name} onClose={close}>
      <Ask
        label={words.label}
        typed={typed}
        marked={found[at] === undefined ? undefined : `ot-jump-${at}`}
        onTyped={type}
        onKey={onKey}
        onClose={close}
      />
      {typed === "" && onPlayer === undefined && (
        <>
          <Examples find={find} onAsk={ask} />
          <AllPages onTake={() => close()} />
        </>
      )}
      {asking.draw(at < 0)}
      {(found.length > 0 || !asking.asked) && (
        <List
          rows={found}
          none={words.none}
          at={at}
          onMark={(row) => setAt(row + ahead)}
          onTake={go}
        />
      )}
      {found.length > 0 && !asking.asked && <Said rows={found} typed={typed} />}
      <Keys />
    </Box>
  );
}

/** Opens the box over the page; a second call while it is open does nothing. */
export function showJump(doc: Document = document, onPlayer?: (player: Opened) => void): void {
  if (doc.querySelector(".ot-jump") !== null) return;
  const host = doc.createElement("div");
  doc.body.append(host);
  const back = doc.activeElement instanceof HTMLElement ? doc.activeElement : null;
  const gone = (): void => {
    render(null, host);
    host.remove();
    back?.focus();
  };
  render(<Jump onGone={gone} onPlayer={onPlayer} />, host);
}
