/**
 * Something opened over the page: the player view (player/PlayerSheet.tsx) and the list of
 * leagues (league/LeagueSheet.tsx). Both are a sheet from the bottom on a phone and a panel
 * on a laptop; this is how either opens, closes and gives the focus back.
 */
import { useLayoutEffect, useRef } from "preact/hooks";

import type { TabHistory } from "../league/tab-history";
import type { OverStep } from "../ui/back-closes";
import { leave } from "../ui/leave";

/** As a real dialog where the browser has one, which keeps the page behind out of reach. */
export function showDialog(dialog: HTMLDialogElement | null): void {
  if (dialog?.showModal) dialog.showModal();
  else dialog?.setAttribute("open", "");
}

interface OverPage {
  readonly tabHistory: TabHistory | undefined;
  /** What opened it, which gets the focus back. */
  readonly from: HTMLElement | null;
  /** Where the focus goes instead, where that has moved on since it opened. */
  readonly returnTo?: () => HTMLElement | null;
  /** An address of its own, read once as it opens. */
  readonly url?: string | undefined;
  /** Puts it in its place and shows it (`showDialog`), before the first paint. */
  readonly show: (dialog: HTMLDialogElement | null) => void;
  readonly onClose: () => void;
}

/** A real dialog: focus goes in and comes back, Escape closes it, the page behind stays
 * still, and the phone's Back button closes it rather than the page. Every way out ends in
 * `gone`, which lets it move away first. `close` takes what to do after that. */
export function useOverPage(props: OverPage) {
  const { tabHistory, onClose } = props;
  const box = useRef<HTMLDialogElement>(null);
  const after = useRef<(() => void) | null>(null);
  const shown = useRef(true);
  const back = useRef<(() => void) | null>(null);
  const step = useRef<OverStep | null>(null);
  const returnTo = useRef(props.returnTo);
  returnTo.current = props.returnTo;
  useLayoutEffect(() => {
    const dialog = box.current;
    const { from, show } = props;
    show(dialog);
    return () => {
      shown.current = false;
      dialog?.close?.();
      (returnTo.current?.() ?? from)?.focus({ preventScroll: true });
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
    const over = tabHistory?.over?.(() => latest.current(), props.url);
    step.current = over ?? null;
    back.current = over?.back ?? null;
    return over?.stop;
  }, [tabHistory]);
  const close = (next?: () => void): void => {
    if (after.current !== null) return; // already on its way out
    after.current = next ?? (() => undefined);
    if (back.current === null) gone();
    else back.current();
  };
  const readdress = (url: string): void => step.current?.readdress?.(url);
  return { box, close, readdress };
}

export interface Slide {
  readonly onPointerDown: (event: PointerEvent) => void;
  readonly onPointerMove: (event: PointerEvent) => void;
  readonly onPointerUp: () => void;
  readonly onPointerCancel: () => void;
}

/** How far down the phone's sheet is pulled before letting go closes it. */
const FAR_ENOUGH = 80;

/** Pulling the sheet's head down on a phone slides it away; let go early, it stays. */
export function useSlide(
  box: { readonly current: HTMLDialogElement | null },
  onAway: () => void,
): Slide {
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
