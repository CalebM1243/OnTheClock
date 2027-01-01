/**
 * "Try again" leaves the page while it asks, and a page that asks again by itself takes the
 * button away too. A person on a keyboard or a screen reader standing on it would be left on
 * nothing, at the top of the page. They wait on the loading line instead, and end on the new
 * button if it failed again, else on the heading of what has loaded. Someone who has moved
 * on meanwhile is left alone.
 */
import type { ComponentChildren, JSX, RefObject } from "preact";
import { useEffect, useLayoutEffect, useRef } from "preact/hooks";

/** The longest a page waits for an answer, and some. */
export const KEEP_PLACE_MS = 40_000;

const LOADING = "[data-loading]";
/** Something is still on its way: a loading line, grey shapes, or an old answer being checked. */
const BUSY = `${LOADING}, .ots-skel, [data-checking]`;

function shown(root: ParentNode, selector: string): HTMLElement | null {
  return (
    Array.from(root.querySelectorAll<HTMLElement>(selector)).find(
      (found) => found.closest("[hidden], [inert]") === null,
    ) ?? null
  );
}

function put(target: HTMLElement): void {
  if (!target.matches("button, [tabindex]")) target.tabIndex = -1;
  target.focus({ preventScroll: true });
}

/** On nothing, or on the loading line it was put on. */
function isFree(): boolean {
  const here = document.activeElement;
  return here === null || here === document.body || here.matches(LOADING);
}

/** The heading nearest to where the button stood. */
function heading(around: readonly Element[]): HTMLElement | null {
  for (const box of around) {
    if (!box.isConnected) continue;
    const found = shown(box, "[data-page-heading]") ?? shown(box, "h1, h2, h3");
    if (found !== null) return found;
  }
  return null;
}

/** For a button that goes away with its box: the keyboard goes on from the page's heading. */
export function focusHeading(): void {
  const found = heading([document.body]);
  if (found !== null) put(found);
}

/** For a button that goes away once what it asked for is kept: when `kept` says it is, the
 * keyboard goes on from the heading of `around` (a box that stays), or else from the page's.
 * Someone who has moved on meanwhile is left alone, and so is a tap, which focuses nothing in
 * Safari. */
export function headingOnceKept(
  button: HTMLElement,
  kept: Promise<boolean>,
  around: Element | null = null,
): void {
  void kept.then((ok) => {
    if (!ok || document.activeElement !== button) return;
    const found = heading(around === null ? [document.body] : [around, document.body]);
    if (found !== null) put(found);
  });
}

/** `view` took the place of another, and the button that asked for it is gone with that one:
 * the keyboard goes on from `title`, the changed box's own heading, or else from the page's.
 * Not as the page opens, nor when what was not known yet (`undefined`) becomes known. */
export function useHeadingOnNew(view: unknown, title?: RefObject<HTMLElement | null>): void {
  const was = useRef(view);
  useEffect(() => {
    const before = was.current;
    was.current = view;
    if (before === undefined || before === view || !isFree()) return;
    // Its code can still be on its way (the live draft's): then once it is here.
    if (title === undefined && heading([document.body]) === null) keep("", [document.body]);
    else if (title === undefined) focusHeading();
    else if (title.current !== null) put(title.current);
  }, [view, title]);
}

let stop: (() => void) | null = null;

function keep(what: string, around: readonly Element[]): void {
  stop?.();
  const place = around.find((box) => box.matches("dialog")) ?? document.body;
  const look = (): void => {
    if (!isFree()) return void stop?.();
    const again = Array.from(place.querySelectorAll<HTMLElement>("[data-asks]")).find(
      (button) => button.dataset.asks === what,
    );
    if (again === undefined && shown(place, BUSY) !== null) {
      const line = shown(place, LOADING);
      if (line !== null && line !== document.activeElement) put(line);
      return;
    }
    stop?.();
    const end = again ?? heading(around);
    if (end !== null) put(end);
  };
  const watcher = new MutationObserver(look);
  const timer = setTimeout(() => stop?.(), KEEP_PLACE_MS);
  stop = () => {
    watcher.disconnect();
    clearTimeout(timer);
    stop = null;
  };
  watcher.observe(place, { childList: true, subtree: true });
}

/** For a button that goes away while the page asks: the keyboard waits on the loading line, and
 * ends on the button with the same `data-asks` once it is back. */
export function useKeptPlace(what: string, ref: RefObject<HTMLButtonElement | null>): void {
  useLayoutEffect(() => {
    const button = ref.current;
    return () => {
      if (button === null || document.activeElement !== button) return;
      const around: Element[] = [];
      for (let box = button.parentElement; box !== null; box = box.parentElement) around.push(box);
      keep(what, around);
    };
  }, [what]);
}

/** A "Try again" button that goes away while the page asks. */
export function AgainButton(props: {
  /** What it asks for: tells it from other such buttons on the page. */
  readonly what: string;
  readonly onClick: () => void;
  readonly kind?: "primary" | "quiet" | undefined;
  readonly children?: ComponentChildren;
}): JSX.Element {
  const { what, kind, onClick } = props;
  const ref = useRef<HTMLButtonElement>(null);
  useKeptPlace(what, ref);
  return (
    <button
      ref={ref}
      type="button"
      class="ot-btn"
      data-kind={kind}
      data-asks={what}
      onClick={onClick}
    >
      {props.children ?? "Try again"}
    </button>
  );
}
