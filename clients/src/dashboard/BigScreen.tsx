/**
 * The draft board on a TV: the whole window (the whole screen where the browser allows),
 * who is on the clock across the top and each new pick held up for four seconds. Nothing of
 * the person's is drawn: the board has no column marked, and nothing here can be opened.
 * Loaded when "Big screen" is pressed (live-part.tsx).
 */
import type { JSX } from "preact";
import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";

import type { DraftPick, DraftSnapshot } from "../core/api.gen";
import type { DraftState, DraftStore } from "../core/state";
import { PlayerPic } from "../ui/PlayerPic";
import { lost, strip, teamName, type Strip } from "./big-screen-words";
import { BIG_SCREEN_CSS } from "./big-screen.styles";
import { LiveGrid } from "./LiveGrid";
import { keepScreenOn } from "./wakelock";

export const CARD_MS = 4_000;
export const IDLE_MS = 3_000;
/** The narrowest a cell gets; more teams than fit at this width scroll sideways. */
const LEAST_CELL = 64;

/** A cell's width so that every team fits across a window: the screen's two 20 px sides,
 * the board's scrollbar, its round column and the 4 px between cells come off first. */
export function cellSize(width: number, teams: number): number {
  return Math.max(LEAST_CELL, Math.floor((width - 40 - 16 - 36) / teams) - 4);
}

/** The text steps up with the cell (big-screen.styles.ts). */
export function cellStep(cell: number): "s" | "m" | "l" | "xl" {
  if (cell < 90) return "s";
  if (cell < 130) return "m";
  return cell < 220 ? "l" : "xl";
}

function useStore(store: DraftStore): DraftState {
  const [state, setState] = useState(store.state);
  useEffect(() => {
    setState(store.state);
    return store.subscribe(setState);
  }, [store]);
  return state;
}

function useTime(now: () => number): number {
  const [time, setTime] = useState(now);
  useEffect(() => {
    const timer = setInterval(() => setTime(now()), 1000);
    return () => clearInterval(timer);
  }, [now]);
  return time;
}

function useWindowSize(): { readonly width: number; readonly height: number } {
  const read = () => ({ width: window.innerWidth, height: window.innerHeight });
  const [size, setSize] = useState(read);
  useEffect(() => {
    const changed = () => setSize(read());
    window.addEventListener("resize", changed);
    return () => window.removeEventListener("resize", changed);
  }, []);
  return size;
}

const keyOf = (pick: DraftPick): string => `${pick.pickNo} ${pick.player.playerKey}`;

/** The newest pick made since the screen was opened, for four seconds; null once it has
 * been shown, or taken back. */
export function useNewPick(picks: readonly DraftPick[]): DraftPick | null {
  const seen = useRef<Set<string> | null>(null);
  const [shown, setShown] = useState<DraftPick | null>(null);
  useEffect(() => {
    const before = seen.current;
    seen.current = new Set(picks.map(keyOf));
    if (before === null) return;
    const fresh = picks.filter((pick) => !pick.isKeeper && !before.has(keyOf(pick)));
    const newest = fresh.sort((a, b) => b.pickNo - a.pickNo)[0];
    if (newest !== undefined) setShown(newest);
    else setShown((was) => (was !== null && seen.current?.has(keyOf(was)) ? was : null));
  }, [picks]);
  useEffect(() => {
    if (shown === null) return undefined;
    const timer = setTimeout(() => setShown(null), CARD_MS);
    return () => clearTimeout(timer);
  }, [shown]);
  return shown;
}

function PickCard(props: { readonly snapshot: DraftSnapshot }): JSX.Element {
  const { snapshot } = props;
  const pick = useNewPick(snapshot.picks);
  return (
    // Always here, so a screen reader hears each card that comes into it.
    <div class="otd-big-pick" role="status">
      {pick === null ? null : <Card key={keyOf(pick)} pick={pick} snapshot={snapshot} />}
    </div>
  );
}

function Card(props: { readonly pick: DraftPick; readonly snapshot: DraftSnapshot }): JSX.Element {
  const { pick, snapshot } = props;
  const { playerKey, name, position, nflTeam } = pick.player;
  const slot = pick.manager.draftSlot ?? pick.draftSlot;
  const how =
    pick.auctionAmount === null
      ? `Round ${pick.round}, pick ${pick.roundPick}`
      : `$${pick.auctionAmount}`;
  return (
    <div class="otd-big-card">
      <PlayerPic
        player={{ playerId: playerKey, name, position, team: nflTeam }}
        source="sleeper"
        size="l"
      />
      <div>
        <p class="otd-big-player">{name}</p>
        <p>{[position, nflTeam].filter(Boolean).join(" · ")}</p>
        <p>{`${teamName(snapshot, pick.manager.platformId, slot)} · ${how}`}</p>
      </div>
    </div>
  );
}

function Top({ words }: { readonly words: Strip }): JSX.Element {
  return (
    <div class="otd-big-top">
      <div class="otd-big-who">
        {words.label === null ? null : <p class="otd-big-label">{words.label}</p>}
        <p class="otd-big-name">{words.name}</p>
      </div>
      <span class="otd-big-time" role="timer" aria-label="Time left">
        {words.time}
      </span>
      <div class="otd-big-side">
        {words.side.map((line) => (
          <span key={line}>{line}</span>
        ))}
      </div>
    </div>
  );
}

function Board({ snapshot }: { readonly snapshot: DraftSnapshot }): JSX.Element {
  const { width, height } = useWindowSize();
  const cell = cellSize(width, snapshot.context.settings.teams);
  return (
    <div class="otd-big-board" data-step={cellStep(cell)} style={{ "--big-cell": `${cell}px` }}>
      {/* Drawn again for another size, so the round under way is brought back into view. */}
      <LiveGrid key={`${width}x${height}`} snapshot={snapshot} slot={null} />
    </div>
  );
}

/** Full screen while the box is open. Refused or missing, the box fills the window; left
 * by the browser's own Escape, the screen closes with it. */
function useFullScreen(box: { current: HTMLElement | null }, close: () => void): void {
  useEffect(() => {
    let was = false;
    const changed = (): void => {
      if (document.fullscreenElement) was = true;
      else if (was) close();
    };
    document.addEventListener("fullscreenchange", changed);
    try {
      void box.current?.requestFullscreen?.()?.catch(() => undefined);
    } catch {
      // Some browsers throw at once instead of refusing.
    }
    return () => document.removeEventListener("fullscreenchange", changed);
  }, []);
}

/** True after three seconds without the pointer or a key: the pointer and Close fade. */
function useIdle(): boolean {
  const [idle, setIdle] = useState(false);
  useEffect(() => {
    let timer = setTimeout(() => setIdle(true), IDLE_MS);
    const moved = (): void => {
      clearTimeout(timer);
      setIdle(false);
      timer = setTimeout(() => setIdle(true), IDLE_MS);
    };
    const events = ["pointermove", "pointerdown", "keydown"] as const;
    for (const name of events) window.addEventListener(name, moved);
    return () => {
      clearTimeout(timer);
      for (const name of events) window.removeEventListener(name, moved);
    };
  }, []);
  return idle;
}

/** Out of full screen, then focus back on what opened the screen: while the screen still
 * holds the display, the browser gives nothing outside it the focus. */
function leave(opener: HTMLElement | null): void {
  const back = (): void => {
    if (opener?.isConnected) opener.focus();
  };
  if (!document.fullscreenElement) back();
  else void document.exitFullscreen().then(back, back);
}

/** Opened as a modal dialog, so the page behind is out of reach and nothing of it shows;
 * closing puts focus back on what opened it. */
function useModal(): { dialog: { current: HTMLDialogElement | null }; open: boolean } {
  const dialog = useRef<HTMLDialogElement | null>(null);
  const [open, setOpen] = useState(false);
  useLayoutEffect(() => {
    const opener = document.activeElement as HTMLElement | null;
    const el = dialog.current;
    if (el?.showModal) el.showModal();
    else el?.setAttribute("open", "");
    setOpen(true);
    return () => {
      el?.close?.();
      leave(opener);
    };
  }, []);
  return { dialog, open };
}

export interface BigScreenProps {
  readonly store: DraftStore;
  readonly onClose: () => void;
  /** For tests and still pictures. */
  readonly now?: (() => number) | undefined;
}

export function BigScreen(props: BigScreenProps): JSX.Element {
  const state = useStore(props.store);
  const time = useTime(props.now ?? Date.now);
  const idle = useIdle();
  const fill = useRef<HTMLDivElement | null>(null);
  const { dialog, open } = useModal();
  useFullScreen(fill, props.onClose);
  useEffect(() => keepScreenOn(), []);
  const snapshot = state.live?.snapshot ?? null;
  return (
    <dialog
      ref={dialog}
      class="otd-big"
      aria-label="Big screen draft board"
      data-idle={idle || undefined}
      onCancel={(event) => {
        event.preventDefault();
        props.onClose();
      }}
      onClose={props.onClose}
    >
      <style>{BIG_SCREEN_CSS}</style>
      <div class="otd-big-fill" ref={fill}>
        <button type="button" class="ot-btn otd-big-close" onClick={props.onClose}>
          Close
        </button>
        {lost(state) ? (
          <p class="otd-big-lost" role="status">
            Waiting for the draft site…
          </p>
        ) : null}
        {snapshot === null ? null : (
          <>
            <Top words={strip(state, snapshot, time)} />
            {/* After the dialog is open: a board in a closed one has no height to scroll. */}
            {open ? <Board snapshot={snapshot} /> : null}
            <PickCard snapshot={snapshot} />
          </>
        )}
      </div>
    </dialog>
  );
}
