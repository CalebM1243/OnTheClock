/** The clock of the practice draft on the page (`clock.ts`), kept going: it watches the
 * time, the server's board, the tab and the connection. Null where there is no clock. */
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "preact/hooks";

import type { DraftSnapshot } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import { asShown, boardNow, type AsShown } from "./as-shown";
import {
  ASLEEP_MS,
  boardCame,
  goOn,
  hold,
  keepRoom,
  letGo,
  look,
  openRoom,
  paceMs,
  ranOut,
  showAll,
  showNext,
  type Room,
  type Why,
} from "./clock";
import type { PracticeState } from "./load";
import type { Sender } from "./sender";

export const TICK_MS = 250;
/** A pick the page has not heard of yet is waited for this long. */
const UNHEARD_MS = 5_000;
/** A connection that comes back this soon was never lost. */
const LOST_MS = 3_000;

export interface Pace {
  readonly room: Room;
  /** The draft as far as it is shown, while the other teams are picking; else null. */
  readonly rolling: AsShown | null;
  readonly pause: () => void;
  readonly goOn: () => void;
  readonly skip: () => void;
}

interface Watched {
  readonly storage: TextStore;
  readonly draft: PracticeState;
  readonly snapshot: DraftSnapshot | null;
  readonly sender: Pick<Sender, "busy">;
  /** "Finish for me" has the wheel. */
  readonly auto: boolean;
  /** The panel's channel is open; undefined before it says. */
  readonly live: boolean | undefined;
  /** Takes a player for the person: their time is up. `failed`: it could not be done. */
  readonly onTimeUp: (failed: () => void) => void;
}

/** The room of this draft, and one way to change it: at once, and kept for a reload. */
function useHeld({ storage, draft }: Watched) {
  const read = (): Room | null => openRoom(storage, boardNow(draft, null), Date.now());
  const now = useRef<{ readonly id: string; room: Room | null } | null>(null);
  const [, redraw] = useState(0);
  if (now.current?.id !== draft.draftId) now.current = { id: draft.draftId, room: read() };
  const held = now.current;
  const change = (next: (room: Room) => Room): void => {
    if (held.room === null) return;
    const room = next(held.room);
    if (room === held.room) return;
    held.room = room;
    keepRoom(storage, room);
    redraw((n) => n + 1);
  };
  return { held, change };
}

type Held = ReturnType<typeof useHeld>;

/** Pauses by itself: another tab or app, a page being closed, no connection. */
function useAway({ held, change }: Held, real: number, live: boolean | undefined): void {
  const stop = (why: Why): void =>
    change((room) =>
      room.turn !== null || room.shown < real ? hold(room, why, Date.now()) : room,
    );
  const last = useRef(stop);
  last.current = stop;
  useEffect(() => {
    const hidden = (): void => {
      if (document.visibilityState === "hidden") last.current("away");
    };
    const offline = (): void => last.current("offline");
    const away = (): void => last.current("away");
    hidden();
    document.addEventListener("visibilitychange", hidden);
    window.addEventListener("pagehide", away);
    window.addEventListener("offline", offline);
    return () => {
      document.removeEventListener("visibilitychange", hidden);
      window.removeEventListener("pagehide", away);
      window.removeEventListener("offline", offline);
    };
  }, [held.id]);
  const was = useRef(false);
  useEffect(() => {
    if (live === true) was.current = true;
    if (live !== false || !was.current) return undefined;
    const timer = setTimeout(() => last.current("offline"), LOST_MS);
    return () => clearTimeout(timer);
  }, [live]);
}

/** Looks at the time while something is under way, and says when it is up. */
function useTicks({ held, change }: Held, running: boolean, w: Watched) {
  const seen = useRef(0);
  const now = useRef(w);
  now.current = w;
  useEffect(() => {
    if (!running) return undefined;
    seen.current = Date.now();
    const timer = setInterval(() => {
      const [before, at] = [seen.current, Date.now()];
      seen.current = at;
      change((room) => look(room, before, at));
      const { room } = held;
      if (room === null || !ranOut(room, at) || room.out !== null) return;
      if (now.current.sender.busy) return;
      change((r) => ({ ...r, out: r.turn }));
      // Not asked for again and again: the draft waits for the person.
      now.current.onTimeUp(() => change((r) => hold({ ...r, out: null }, "offline", Date.now())));
    }, TICK_MS);
    return () => clearInterval(timer);
  }, [running, held]);
  return seen;
}

export function useRoom(w: Watched): Pace | null {
  const { draft, snapshot, sender, auto } = w;
  const all = useHeld(w);
  const { held, change } = all;
  const board = useMemo(() => boardNow(draft, snapshot), [draft, snapshot]);
  // Before the page is drawn: a pick is never seen for a moment and then hidden.
  useLayoutEffect(() => {
    change((room) => {
      const next = boardCame(room, board, Date.now());
      return auto ? letGo(next) : next;
    });
  }, [board, auto]);
  const { busy } = sender;
  useLayoutEffect(() => {
    const now = Date.now();
    change((room) => {
      if (auto) return room;
      if (busy) return hold(room, "sending", now);
      return room.paused === "sending" ? goOn(room, board, now) : room;
    });
  }, [busy]);
  useAway(all, board.real, w.live);
  const { room } = held;
  const shown = room === null ? 0 : room.shown;
  const behind = room !== null && !auto && shown < board.real;
  const rolling = useMemo(
    () => (behind ? asShown(draft, snapshot, shown) : null),
    [behind, draft, snapshot, shown],
  );
  const still = room === null || room.paused !== null;
  const seen = useTicks(all, !still && (behind || room.turn !== null), w);
  const heard = rolling?.coming[0]?.pickNo === shown + 1;
  const wait = board.kept?.has(shown + 1) === true ? 0 : heard ? paceMs(shown + 1) : UNHEARD_MS;
  useEffect(() => {
    if (!behind || still) return undefined;
    const timer = setTimeout(() => {
      const now = Date.now();
      // The phone slept through it: the tick says so.
      const slept = now - seen.current > ASLEEP_MS;
      change((r) => (slept ? look(r, seen.current, now) : showNext(r, board, now)));
    }, wait);
    return () => clearTimeout(timer);
  }, [behind, still, shown, wait, board]);
  if (room === null) return null;
  return {
    room,
    rolling,
    pause: () => change((r) => hold(r, "you", Date.now())),
    goOn: () => change((r) => goOn(r, board, Date.now())),
    skip: () => change((r) => showAll(r, board, Date.now())),
  };
}
