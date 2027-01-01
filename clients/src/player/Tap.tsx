/**
 * A player's picture that opens his player view (issue: one view, the same on every page).
 * A page wraps its content in `PlayerOpener`; a row uses `Tap` where it drew `Pic`. The view
 * itself (PlayerSheet.tsx, its chart, its styles) is one extra script, fetched at the first
 * tap, so a page that is only read never loads it.
 */
import type { ComponentChildren, FunctionComponent, JSX } from "preact";
import { createContext } from "preact";
import { useCallback, useContext, useEffect, useRef, useState } from "preact/hooks";

import type { PeekProps } from "./Peek";
import type { PlayerPlace as PeekPlace } from "./load";

import type { PicPlayer, PicSize } from "../ui/PlayerPic";
import { Icon } from "../site/Icon";
import { Pic } from "../ui/pics";
import { onPlayerWish, takePlayerWish } from "./address";
import { around, tappable, type Around } from "./list";
import { loadRemembered } from "../dashboard/remembered";
import { browserStore } from "../site/browser-store";
import type { SheetProps } from "./PlayerSheet";
import type { Standing } from "../board/standing";
import type { BoardOut } from "../core/api.gen";

/** A league of the person's; `username` is Sleeper's way of saying whose team. */
export interface PlayerLeague {
  readonly platform: "sleeper" | "espn" | "yahoo";
  readonly leagueId: string;
  readonly username: string;
}

/** What the row already knows about him: shown at once, before the server answers. */
export interface TapPlayer extends PicPlayer {
  readonly injury?: string | null;
  /** His league, where that isn't the one the page has chosen (a list over all leagues). */
  readonly at?: PlayerLeague | undefined;
  /** A page that already holds his numbers gives them here: the view then shows these and
   * asks the server nothing (the prep pages). */
  readonly facts?: Facts | undefined;
  /** `playerId` is Sleeper's although the page's league may not be: found by name. */
  readonly bySleeperId?: boolean | undefined;
}

/** One tile of the view; a number the page doesn't have is left out, not shown empty. */
export interface Fact {
  readonly name: string;
  readonly value: string;
  readonly under?: string | undefined;
  /** The value where `under` isn't shown (the hover card), when it can't stand alone. */
  readonly alone?: string | undefined;
}

/** A way on from the view: a page to open, or something to do once it is closed. */
export type Way =
  | { readonly label: string; readonly href: string }
  | { readonly label: string; readonly run: () => void };

export interface Facts {
  readonly tiles: readonly Fact[];
  readonly ways?: readonly Way[];
  /** Said when the page has no number for him yet. */
  readonly note?: string;
  /** His earlier seasons follow the page's facts, asked without a league, and nothing
   * else is asked (a league that hasn't drafted has no numbers of its own). */
  readonly earlier?: boolean;
  /** "Since last season" may be asked for under them (a prep page, not a live draft). */
  readonly since?: boolean;
  /** A page's own part, under the tiles. */
  readonly extra?: ComponentChildren;
  /** Where he stands at his position; worked out only when his view opens. */
  readonly standing?: () => Standing;
  /** The same facts by another reading of the list: it can change under the open view. */
  readonly by?: (board: BoardOut) => Facts | null;
  /** The view's facts for one of the players around him. */
  readonly open?: (playerId: string) => TapPlayer | null;
}

/** `from`: the button that was tapped. Safari gives a clicked button no focus, so the view
 * can't find it by itself to open beside it and to hand the focus back. */
type Open = (player: TapPlayer, from: HTMLElement) => Promise<void>;
const OpenPlayer = createContext<Open | null>(null);
const AskingPlace = createContext<PeekPlace | null>(null);
type Leave = (then?: () => void) => void;
const LeavePlayer = createContext<Leave>(() => undefined);

/** A mouse came to rest on a name, or left it. Nothing for a finger or a pen. */
interface Mouse {
  readonly over: (player: TapPlayer, e: PointerEvent) => void;
  readonly out: () => void;
}
const Resting = createContext<Mouse | null>(null);

/** How long the mouse rests before the card shows, and how long it has to reach it. */
export const REST_MS = 300;
export const REACH_MS = 150;

interface Rested {
  readonly Card: FunctionComponent<PeekProps>;
  readonly player: TapPlayer;
  readonly from: HTMLElement;
  readonly x: number;
}

/** Only where there is a real mouse, not over the full view and not where `off`. */
function restsHere(e: PointerEvent, from: HTMLElement): boolean {
  return (
    e.pointerType === "mouse" &&
    window.matchMedia("(hover: hover) and (pointer: fine)").matches &&
    from.closest("dialog") === null &&
    document.querySelector("dialog[open]") === null
  );
}

/** The small card under a resting mouse (#2227): when it shows and when it goes. The card
 * itself is one more script, fetched the first time. */
function usePeek(off: boolean) {
  const [shown, setShown] = useState<Rested | null>(null);
  const wait = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const turn = useRef(0);
  const [mouse] = useState(() => {
    const hold = (): void => clearTimeout(wait.current);
    const close = (): void => {
      turn.current += 1;
      hold();
      setShown(null);
    };
    const out = (): void => {
      turn.current += 1;
      hold();
      wait.current = setTimeout(close, REACH_MS);
    };
    const over = (player: TapPlayer, e: PointerEvent): void => {
      const from = e.currentTarget as HTMLElement;
      const x = e.clientX;
      if (off || !restsHere(e, from)) return;
      close();
      const mine = turn.current;
      wait.current = setTimeout(() => {
        import("./Peek").then(
          ({ Peek }) => {
            if (turn.current === mine) setShown({ Card: Peek, player, from, x });
          },
          () => undefined, // Only an extra: a click still opens him and says what failed.
        );
      }, REST_MS);
    };
    return { over, out, hold, close };
  });
  return { shown, mouse };
}

/** Closes the open view, if any (the draft: your turn has started), then runs `then`. */
export function useLeavePlayer(): Leave {
  return useContext(LeavePlayer);
}

/** How this page asks for a player, for a row that shows some of his numbers in place; `null`
 * where it can't. */
export function usePlayerPlace(): PeekPlace | null {
  return useContext(AskingPlace);
}

/** Opens his full view, as a tap on his picture does; `null` without an opener. */
export function useOpenPlayer(): Open | null {
  return useContext(OpenPlayer);
}

/** Whether the player view can ask for him: not without an id (a row from an older server),
 * nor by ESPN's alone ("espn:123"). */
function asked(playerId: string): boolean {
  return playerId !== "" && !playerId.startsWith("espn:");
}

/** Whether `Tap` draws him as a button here (its label then says his name). */
export function useOpens(playerId: string): boolean {
  return useContext(OpenPlayer) !== null && asked(playerId);
}

/** His picture as a button. Its touch area covers the row that holds it (a parent with
 * `ot-taps`); other buttons in the row stay above it. Without an opener, only the picture. */
export function Tap(props: {
  readonly player: TapPlayer;
  readonly size?: PicSize;
  /** Only the picture opens him: the rest of the row does something else. */
  readonly alone?: boolean;
  /** The picture the page draws itself (the prep pages say which site it is from). */
  readonly pic?: JSX.Element;
  /** What the button calls him, where the words drawn on it are not his whole name. */
  readonly called?: string;
}): JSX.Element {
  const { player, alone = false } = props;
  const open = useContext(OpenPlayer);
  const [busy, setBusy] = useState(false);
  const mouse = useContext(Resting);
  const pic = props.pic ?? (
    <Pic player={player} {...(props.size === undefined ? {} : { size: props.size })} />
  );
  if (open === null || !asked(player.playerId)) return pic;
  const press = ({ currentTarget }: { readonly currentTarget: HTMLElement }): void => {
    setBusy(true);
    void open(player, currentTarget).then(() => setBusy(false));
  };
  return (
    <button
      ref={(button) => void (button && tappable.set(button, player))}
      type="button"
      class="ot-tap"
      data-alone={alone}
      data-player={player.playerId}
      aria-haspopup="dialog"
      aria-busy={busy}
      aria-label={`${props.called ?? player.name}, player details`}
      onClick={press}
      onPointerEnter={(e) => mouse?.over(player, e)}
      onPointerLeave={mouse?.out}
    >
      {pic}
    </button>
  );
}

/** A name inside a sentence, as a button that reads like the words around it. A span and not
 * a `<button>`: a button can't break across two lines, and the words must wrap as they did.
 * Without an opener or an id it is plain text. Not inside another button, link or `summary`. */
export function TapName(props: {
  readonly player: TapPlayer;
  /** What the sentence calls him, where that isn't his whole name. */
  readonly children?: ComponentChildren;
  /** His picture beside it is already the button: the name takes a finger or the mouse, and
   * is no second stop for a keyboard or a screen reader. */
  readonly beside?: boolean;
}): JSX.Element {
  const { player, beside = false } = props;
  const words = props.children ?? player.name;
  const open = useContext(OpenPlayer);
  const [busy, setBusy] = useState(false);
  const mouse = useContext(Resting);
  if (open === null || player.playerId === "") return <>{words}</>;
  const press = (from: HTMLElement): void => {
    setBusy(true);
    void open(player, from).then(() => setBusy(false));
  };
  return (
    <span
      {...(beside
        ? { tabIndex: -1 }
        : { role: "button", tabIndex: 0, "aria-haspopup": "dialog" as const })}
      class="ot-tapname"
      data-player={player.playerId}
      aria-busy={busy}
      onClick={(e) => press(e.currentTarget)}
      onPointerEnter={(e) => mouse?.over(player, e)}
      onPointerLeave={mouse?.out}
      onKeyDown={(e) => {
        if (e.key !== "Enter" && e.key !== " ") return;
        e.preventDefault(); // Space would scroll the page
        press(e.currentTarget);
      }}
    >
      {words}
    </span>
  );
}

/** A player a sentence names. */
export type Named = Pick<TapPlayer, "name" | "playerId"> & Partial<TapPlayer>;

/** A sentence of ours with each of these players' names made a `TapName`. Only for words the
 * page filled with those very players: free text is never searched for names. */
export function withNames(
  text: string,
  players: readonly (Named | null | undefined)[],
): ComponentChildren {
  // The longest first: "Josh Allen" must not be taken out of a "Josh Allenby".
  const named = players
    .filter((p): p is Named => !!p && p.name !== "" && p.playerId !== "")
    .sort((a, b) => b.name.length - a.name.length);
  const [first, ...rest] = named;
  if (first === undefined) return text;
  const parts = text.split(first.name);
  return parts.flatMap((part, i) => {
    const before = withNames(part, rest);
    if (i === 0) return [before];
    const player = { position: null, team: null, ...first };
    return [<TapName key={i} player={player} />, before];
  });
}

/** Why the view's script didn't come: the page itself still does, so the app was updated and
 * the old script is gone; or it doesn't, and the connection is the trouble. */
async function whyMissing(): Promise<"updated" | "offline"> {
  try {
    const answer = await fetch(location.pathname, { cache: "no-store" });
    return answer.ok ? "updated" : "offline";
  } catch {
    return "offline";
  }
}

interface Missing {
  readonly name: string;
  readonly why: "updated" | "offline";
}

/** Said at the foot of the page until it is closed or another tap works. */
function Failed(props: { readonly missing: Missing; readonly onClose: () => void }): JSX.Element {
  const { name, why } = props.missing;
  return (
    <div class="ot-tap-failed" role="alert">
      <p>
        {name}'s details didn't load.{" "}
        {why === "updated"
          ? "Handcuff was updated since you opened this page."
          : "Check your internet, then tap the picture again."}
      </p>
      {why === "updated" && (
        <button type="button" class="ot-btn" onClick={() => location.reload()}>
          Reload
        </button>
      )}
      <button type="button" class="ot-tap-close" aria-label="Close" onClick={props.onClose}>
        <Icon name="x" />
      </button>
    </div>
  );
}

type Where = Omit<SheetProps, "player" | "from" | "onClose" | "leaving" | "onLeft">;

/** Where the view asks about him. A page with a league of its own says so (`storage` and
 * the rest); any other gets the chosen league, or none. In a live draft (`place`) nothing is
 * asked: the draft's own facts stay and the advice stays in view. */
function askingFrom(own: Where): Where {
  if (own.storage !== undefined || own.place !== undefined) return own;
  // The build draws some pages into their HTML, with no browser to ask.
  if (typeof location === "undefined") return own;
  const storage = browserStore();
  return {
    ...own,
    storage,
    fetch: (url, init) => fetch(url, init),
    serverUrl: location.origin,
    token: loadRemembered(storage).token,
    chosen: true,
  };
}

/** What the card needs to ask the server, where the page gave it. */
function placeFor(place: Partial<PeekPlace> & Pick<PeekPlace, "platform">): PeekPlace | null {
  const { serverUrl, storage, fetch, token, platform } = place;
  if (serverUrl === undefined || storage === undefined || fetch === undefined) return null;
  const chosen = place.chosen === true;
  return { serverUrl, storage, fetch, token: token ?? "", platform, chosen };
}

interface Tapped {
  readonly player: TapPlayer;
  readonly from: HTMLElement;
  readonly list: Around;
}

/** Opens the player an address asked for, on his row where the page shows it. */
function usePlayerWish(here: boolean, open: Open): void {
  const latest = useRef(open);
  latest.current = open;
  useEffect(() => {
    if (!here) return;
    const show = (): void => {
      const id = takePlayerWish();
      if (id === null) return;
      const rows = document.querySelectorAll<HTMLElement>(".ot-tap[data-player]");
      const row = [...rows].find((button) => button.dataset["player"] === id);
      const player = (row && tappable.get(row)) ?? {
        playerId: id,
        name: "",
        position: null,
        team: null,
      };
      void latest.current(player, row ?? document.body);
    };
    show();
    return onPlayerWish(show);
  }, [here]);
}

export function PlayerOpener(
  props: Omit<SheetProps, "player" | "from" | "onClose" | "leaving" | "onLeft"> & {
    readonly children: ComponentChildren;
    /** No small card at the mouse (the live draft, where every second counts). */
    readonly noPeek?: boolean;
  },
): JSX.Element {
  const { children, noPeek = false, ...own } = props;
  const place = askingFrom(own);
  const { shown, mouse } = usePeek(noPeek);
  const [Sheet, setSheet] = useState<FunctionComponent<SheetProps> | null>(null);
  const [tapped, setTapped] = useState<Tapped | null>(null);
  const [missing, setMissing] = useState<Missing | null>(null);
  const [leaving, setLeaving] = useState(false);
  const open: Open = (player, from) => {
    mouse.close();
    setMissing(null);
    setLeaving(false);
    return import("./PlayerSheet").then(
      (module) => {
        setSheet(() => module.PlayerSheet);
        // A name tapped inside the view shows him there; closing still returns to the page.
        const within = from.closest("dialog.otv") !== null;
        setTapped((was) => {
          if (!within || was === null) return { player, from, list: around(from) };
          // A name tapped inside the view is a man of the same league.
          const { at } = was.player;
          return { ...was, player: at === undefined ? player : { at, ...player } };
        });
      },
      async () => setMissing({ name: player.name, why: await whyMissing() }),
    );
  };
  // A followed or reloaded address of a player, on the League page.
  usePlayerWish(place.tabHistory !== undefined && place.view !== undefined, open);
  const left = useRef<(() => void) | undefined>(undefined);
  const leave = useCallback<Leave>((then) => {
    left.current = then;
    setLeaving(true);
  }, []);
  return (
    <OpenPlayer.Provider value={open}>
      <AskingPlace.Provider value={placeFor(place)}>
        <LeavePlayer.Provider value={leave}>
          <Resting.Provider value={mouse}>{children}</Resting.Provider>
          {shown !== null && (
            <shown.Card
              key={shown.player.playerId}
              player={shown.player}
              from={shown.from}
              x={shown.x}
              place={placeFor(place)}
              onHold={mouse.hold}
              onLeave={mouse.out}
              onClose={mouse.close}
              onOpen={() => void open(shown.player, shown.from)}
            />
          )}
          {missing !== null && <Failed missing={missing} onClose={() => setMissing(null)} />}
          {Sheet !== null && tapped !== null && (
            <Sheet
              {...place}
              {...tapped}
              leaving={leaving}
              onLeft={left.current}
              onClose={() => setTapped(null)}
            />
          )}
        </LeavePlayer.Provider>
      </AskingPlace.Provider>
    </OpenPlayer.Provider>
  );
}

/* `.ot-tapname`: padding on words in a line makes them easier to hit and moves nothing.
 * `.ot-tap-over`: the picture's own size, for a `Tap` laid over a button that draws it.
 * The narrow who-lasts table hides its pictures (ui/styles.ts): the button lies on the name. */
export const TAP_CSS = `
.ot-taps { position: relative; }
:is(#app, .ots-frame) .ot-tap { display: inline-block; flex: none; min-height: 0; margin: -8px; padding: 8px; border: 0; border-radius: var(--ot-radius-md); background: none; color: inherit; line-height: 0; cursor: pointer; }
/* Two halves of one move lie close under each other: each picture keeps to its own. */
:is(#app, .ots-frame) .otl-half .ot-tap { margin: -2px -8px; padding: 2px 8px; }
:is(#app, .ots-frame) .otl-half-out .ot-tap { margin: -6px -8px; padding: 6px 8px; }
.ot-tap::after { content: ""; position: absolute; inset: 0; border-radius: var(--ot-radius-md); transition: background-color var(--ot-fast); }
.ot-tap[data-alone="true"] { position: relative; z-index: 2; }
/* In the draft panel the picture's button takes the name beside it too (#3150). */
.otc-player:has(> .ot-tap), .otc-lead-who:has(> .ot-tap) { position: relative; min-height: var(--ot-control); }
:is(#app, .ots-frame) :is(.otc-player, .otc-lead-who) > .ot-tap[data-alone="true"] { position: static; }
:is(.otc-player, .otc-lead-who):has(> .ot-tap) :is(a, summary, button:not(.ot-tap)) { position: relative; z-index: 1; }
:is(#app, .ots-frame) .ot-tap:focus-visible { outline: none; }
.ot-tap:focus-visible::after { outline: 2px solid var(--ot-focus); outline-offset: 2px; }
.ot-tap:active::after { background: color-mix(in srgb, var(--ot-text) 9%, transparent); transition-duration: 0s; }
.ot-tap[aria-busy="true"] .op-pic { opacity: .55; }
.ot-taps :is(a, button:not(.ot-tap), select, input, .ot-tapname) { position: relative; z-index: 1; }
.ot-tapname { padding: 5px 0; border-radius: var(--ot-radius-sm); cursor: pointer; text-decoration: underline; text-decoration-color: color-mix(in srgb, currentColor 40%, transparent); text-decoration-thickness: 1px; text-underline-offset: 3px; }
.ot-tapname:focus-visible { outline: 2px solid var(--ot-focus); outline-offset: 0; }
.ot-tapname[aria-busy="true"] { opacity: .55; }
@media (hover: hover) { .ot-tapname:hover { text-decoration-color: currentColor; } }
.ot-tap-over { display: block; width: var(--d, 40px); height: var(--d, 40px); }
@container (max-width: 21em) { .otc-table[data-cols="odds"] .otc-starred .otc-player { position: relative; } :is(#app, .ots-frame) .otc-table[data-cols="odds"] .otc-starred .ot-tap { position: absolute; inset: 0; margin: 0; padding: 0; } }
@media (hover: hover) { .ot-tap:hover .op-disc { box-shadow: 0 0 0 2px var(--ot-line-strong); } .ot-taps:has(> .ot-tap:hover) strong { text-decoration: underline; text-underline-offset: 3px; } }
.ot-tap-failed { position: fixed; z-index: 40; left: var(--ot-space-3); right: var(--ot-space-3); bottom: max(var(--ot-space-4), env(safe-area-inset-bottom)); max-width: 420px; margin: 0 auto; padding: var(--ot-space-2) var(--ot-space-2) var(--ot-space-2) var(--ot-space-4); display: flex; align-items: center; gap: var(--ot-space-2); border-radius: var(--ot-radius-md); background: var(--ot-bad-bg); color: var(--ot-text); }
.ot-tap-failed p { flex: 1; min-width: 0; margin: 0; }
.ot-tap-close { flex: none; display: grid; place-items: center; width: var(--ot-control); height: var(--ot-control); padding: 0; border: 0; border-radius: 50%; background: none; color: inherit; cursor: pointer; }
.ot-tap-close svg { width: 20px; height: 20px; }
`;
