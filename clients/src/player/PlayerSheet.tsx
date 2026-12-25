/**
 * The player view: a sheet from the bottom of a phone, a panel at the right of a laptop. It
 * shows what the page it was opened from already holds about one player, and asks the server
 * nothing. It gives no advice of its own. Loaded with `import()` by Tap.tsx, never by a page.
 */
import type { JSX } from "preact";
import { useEffect, useLayoutEffect, useRef } from "preact/hooks";

import { injuryView } from "../core/injury";
import type { Platform } from "../league/load";
import { browserTabHistory, type TabHistory } from "../league/tab-history";
import { Icon } from "../site/Icon";
import { leave } from "../ui/leave";
import { PlayerPic } from "../ui/PlayerPic";
import { teamWash } from "../ui/team-colors";
import { SHEET_CSS } from "./styles";
import type { Facts, TapPlayer } from "./Tap";

export interface SheetProps {
  readonly platform: Platform;
  readonly player: TapPlayer;
  /** The picture that was tapped: the view opens beside its row and gives it the focus back. */
  readonly from: HTMLElement;
  readonly onClose: () => void;
  /** Where it sits on a computer: the right edge, or so as to leave the draft's advice in
   * view (`left`, or `rail`: as narrow as the team column it was opened from). */
  readonly place?: "left" | "rail" | undefined;
  /** It must go now (the person's turn has started). */
  readonly leaving?: boolean | undefined;
}

/** On a computer in the practice room: next to the row that was tapped, its top level
 * with the row's, so the list, the title and the advice stay readable. Where the page has
 * one column (an upright tablet) there is no room beside it: it opens under the row, or
 * over it near the bottom. */
function besideRow(dialog: HTMLElement | null, from: HTMLElement): void {
  const row = from.closest(".ot-taps");
  if (dialog === null || row === null || globalThis.innerWidth < 700) return;
  const at = row.getBoundingClientRect();
  const { offsetWidth: width, offsetHeight: height } = dialog;
  // Someone up for bids is on the right with the advice: the view goes to its left.
  const left = row.matches(".otc-block") ? at.left - 16 - width : at.right + 16;
  const fits = left >= 8 && left + width <= globalThis.innerWidth - 8;
  const under = at.bottom + 8;
  const over = at.top - 8 - height;
  const top = fits ? at.top : under + height <= globalThis.innerHeight - 8 ? under : over;
  dialog.style.setProperty("left", `${Math.round(fits ? left : Math.max(at.left, 8))}px`);
  dialog.style.setProperty("top", `${Math.round(top)}px`);
}

/** A card opened beside a row near the bottom is moved up until it is all on the screen. */
function keepInWindow(dialog: HTMLElement | null): void {
  if (dialog === null || dialog.style.top === "") return;
  const room = globalThis.innerHeight - dialog.offsetHeight - 8;
  const top = Math.max(8, Math.min(parseFloat(dialog.style.top), room));
  dialog.style.setProperty("top", `${Math.round(top)}px`);
}

/** The sheet as a real dialog: focus goes in and comes back, Escape closes it, the page
 * behind stays still, and the phone's Back button closes it rather than the page. Every way
 * out ends in `gone`, which lets it move away first. `close` takes what to do after that. */
function useSheet(props: SheetProps) {
  const { onClose } = props;
  // These pages keep no tab history; Back still closes the view.
  const own = useRef<TabHistory | undefined>(undefined);
  own.current ??= browserTabHistory(window);
  const tabHistory = own.current;
  const box = useRef<HTMLDialogElement>(null);
  const after = useRef<(() => void) | null>(null);
  const shown = useRef(true);
  const back = useRef<(() => void) | null>(null);
  useLayoutEffect(() => {
    // Below the site's menu, or on the draft page below the clock, which stays in view.
    const above = props.place === "rail" ? ".otc-clock" : ".ots-header";
    const menu = document.querySelector(above)?.getBoundingClientRect().bottom ?? 0;
    box.current?.style.setProperty("--otv-top", `${Math.max(0, Math.round(menu))}px`);
    const { from } = props;
    const dialog = box.current;
    if (dialog?.showModal) dialog.showModal();
    else dialog?.setAttribute("open", "");
    // Once it is open: only then does it have a width.
    if (props.place === "left") besideRow(dialog, from);
    keepInWindow(dialog);
    return () => {
      shown.current = false;
      dialog?.close?.();
      from.focus({ preventScroll: true });
    };
  }, []);
  const gone = (): void => {
    after.current ??= () => undefined; // Back: a second close has nothing left to do
    const next = after.current;
    leave(box.current, () => {
      if (!shown.current) return; // the page it stood on is gone too
      onClose();
      next();
    });
  };
  const latest = useRef(gone);
  latest.current = gone;
  // Before the first paint, so there is no moment in which Back would leave the page.
  useLayoutEffect(() => {
    const over = tabHistory?.over?.(() => latest.current());
    back.current = over?.back ?? null;
    return over?.stop;
  }, [tabHistory]);
  const close = (next?: () => void): void => {
    if (after.current !== null) return; // already on its way out
    after.current = next ?? (() => undefined);
    if (back.current === null) gone();
    else back.current();
  };
  return { box, close };
}

interface Slide {
  readonly onPointerDown: (event: PointerEvent) => void;
  readonly onPointerMove: (event: PointerEvent) => void;
  readonly onPointerUp: () => void;
  readonly onPointerCancel: () => void;
}

/** How far down the phone's sheet is pulled before letting go closes it. */
const FAR_ENOUGH = 80;

/** Pulling the sheet's head down on a phone slides it away; let go early, it stays. */
function useSlide(box: { readonly current: HTMLDialogElement | null }, onAway: () => void): Slide {
  const from = useRef<number | null>(null);
  const by = useRef(0);
  const move = (px: number): void => {
    by.current = px;
    box.current?.style.setProperty("transform", px === 0 ? "" : `translateY(${px}px)`);
  };
  const drop = (): void => {
    from.current = null;
    move(0);
  };
  return {
    onPointerDown: (event) => {
      if (event.pointerType !== "touch" || globalThis.innerWidth >= 700) return;
      from.current = event.clientY;
    },
    onPointerMove: (event) => {
      if (from.current !== null) move(Math.max(0, event.clientY - from.current));
    },
    onPointerUp: () => {
      if (by.current > FAR_ENOUGH) onAway();
      else drop();
    },
    onPointerCancel: drop,
  };
}

function Injury({ status }: { readonly status: string | null }): JSX.Element | null {
  if (status === null || status === "") return null;
  const known = injuryView(status);
  return (
    <span class="otv-hurt" data-quiet={known?.quiet === true}>
      {known?.tag ?? status}
    </span>
  );
}

function Head(props: {
  readonly place: SheetProps;
  readonly onClose: () => void;
  readonly slide: Slide;
}): JSX.Element {
  const { place } = props;
  const { player } = place;
  const { position, team } = player;
  return (
    <div class="otv-head" style={{ "--team": teamWash(team) }} {...props.slide}>
      <span class="otv-grab" aria-hidden="true" />
      <PlayerPic player={player} source={place.platform} size="l" />
      <div class="otv-who">
        <h2 id="otv-name">{player.name}</h2>
        <p class="otv-meta">
          {position !== null && (
            <span class="ot-pos" data-pos={position}>
              {position}
            </span>
          )}
          {team !== null && <span>{team}</span>}
          <Injury status={player.injury ?? null} />
        </p>
      </div>
      <button type="button" class="otv-close" aria-label="Close" onClick={props.onClose}>
        <Icon name="x" />
      </button>
    </div>
  );
}

function Tile(props: {
  readonly name: string;
  readonly value: string;
  /** A small line or two under the number. */
  readonly under: readonly string[];
}): JSX.Element {
  return (
    <div class="otv-tile">
      <dt>{props.name}</dt>
      <dd>
        <strong>{props.value}</strong>{" "}
        {props.under.map((line) => (
          <span key={line}>{line} </span>
        ))}
      </dd>
    </div>
  );
}

/** His numbers as the page already had them: no request. */
function FactsBody(props: {
  readonly facts: Facts;
  readonly close: (next?: () => void) => void;
}): JSX.Element {
  const { facts, close } = props;
  const ways = facts.ways ?? [];
  return (
    <div class="otv-body">
      {facts.note !== undefined && <p class="otv-note">{facts.note}</p>}
      {facts.tiles.length > 0 && (
        <dl class="otv-tiles">
          {facts.tiles.map((tile) => (
            <Tile
              key={tile.name}
              name={tile.name}
              value={tile.value}
              under={tile.under === undefined ? [] : [tile.under]}
            />
          ))}
        </dl>
      )}
      {ways.length > 0 && (
        <div class="otv-actions">
          {ways.map((way) =>
            "href" in way ? (
              <a key={way.label} class="ot-btn" href={way.href}>
                {way.label}
              </a>
            ) : (
              <button key={way.label} type="button" class="ot-btn" onClick={() => close(way.run)}>
                {way.label}
              </button>
            ),
          )}
        </div>
      )}
    </div>
  );
}

export function PlayerSheet(props: SheetProps): JSX.Element {
  const { box, close } = useSheet(props);
  useEffect(() => {
    if (props.leaving === true) close();
  }, [props.leaving]);
  const slide = useSlide(box, () => close());
  return (
    <dialog
      ref={box}
      class="otv"
      data-place={props.place}
      aria-labelledby="otv-name"
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      onClick={(e) => {
        if (e.target === box.current) close(); // the shade around it
      }}
    >
      <style>{SHEET_CSS}</style>
      <div class="otv-in">
        <Head place={props} onClose={() => close()} slide={slide} />
        <FactsBody facts={props.player.facts} close={close} />
      </div>
    </dialog>
  );
}
