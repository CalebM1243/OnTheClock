/** The League page's section buttons: the main pages and a "More" button that opens the
 * list of the rest. They fit a 360 px phone; if a narrower screen needs it, the row scrolls
 * sideways with an edge fade, and the chosen one is kept in view. On a phone the row
 * stays at the top of the screen while the page scrolls under it. */
import type { JSX } from "preact";
import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";

import { afterPaint } from "../ui/after-paint";
import { MORE_ID } from "./MoreList";
import { isMoreTab, UNDER } from "./tabs";
import type { LeagueTab } from "./types";

/** The mark under the chosen tab starts where the last one was and slides to its new place. */
function useSlidingMark(bar: { readonly current: HTMLDivElement | null }, view: string): void {
  const last = useRef<{ left: number; width: number } | null>(null);
  useLayoutEffect(() => {
    const chosen = bar.current?.querySelector<HTMLElement>('[aria-pressed="true"]');
    if (!chosen) return;
    const from = last.current;
    const to = { left: chosen.offsetLeft, width: chosen.offsetWidth };
    last.current = to;
    if (from === null || from.left === to.left || to.width === 0) return;
    if (globalThis.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const start = `translateX(${from.left - to.left}px) scaleX(${from.width / to.width})`;
    chosen.animate?.([{ transform: start }, { transform: "none" }], {
      duration: 200,
      easing: "ease-out",
      pseudoElement: "::after",
    });
  }, [view]);
}

/** The stuck row's height, for jumps to a card to stop below it (league/styles.ts). */
const HEIGHT = "--otl-stick-h";
/** A row taller than this part of the screen (very large text) scrolls away as before. */
const LARGEST_PART = 4;

/** Marks the row's wrapper once it has stuck (`data-stuck`), or says that it is too tall
 * to stick (`data-loose`). Set on the element itself: a scroll draws nothing again. */
function useStuck(wrap: { readonly current: HTMLDivElement | null }): void {
  useEffect(() => {
    const el = wrap.current;
    if (el === null) return undefined;
    const root = document.documentElement;
    const check = (): void => {
      el.toggleAttribute("data-loose", el.offsetHeight > globalThis.innerHeight / LARGEST_PART);
      const style = getComputedStyle(el);
      const stuck =
        style.position === "sticky" &&
        globalThis.scrollY > 0 &&
        el.getBoundingClientRect().top <= (parseFloat(style.top) || 0) + 0.5;
      el.toggleAttribute("data-stuck", stuck);
    };
    const resized = (): void => {
      root.style.setProperty(HEIGHT, `${el.offsetHeight}px`);
      check();
    };
    globalThis.addEventListener("scroll", check, { passive: true });
    globalThis.addEventListener("resize", resized);
    const watcher = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(resized);
    watcher?.observe(el);
    resized();
    return () => {
      globalThis.removeEventListener("scroll", check);
      globalThis.removeEventListener("resize", resized);
      watcher?.disconnect();
      root.style.removeProperty(HEIGHT);
    };
  }, []);
}

/** A tap marks its button at once and the page follows after the next paint: drawing a full
 * Lineup or Waivers takes a phone 0.2 to 0.6 s, in which the tap looked missed. Another tap
 * in between wins. */
function useMarkFirst(view: string, onPick: (id: string) => void) {
  const [ahead, setAhead] = useState<string | null>(null);
  const drop = useRef<(() => void) | undefined>(undefined);
  // The page has moved, by this tap or by Back: what is open is marked again.
  useLayoutEffect(() => {
    setAhead(null);
    return () => drop.current?.();
  }, [view]);
  const pick = (id: string): void => {
    drop.current?.();
    setAhead(id);
    // The open tab's own button closes what is open over it (both lineups): at once.
    if (id === view) onPick(id);
    else drop.current = afterPaint(() => onPick(id));
  };
  return [ahead ?? view, pick] as const;
}

export function TabBar(props: {
  readonly tabs: readonly LeagueTab[];
  readonly view: string;
  readonly onPick: (id: string) => void;
}): JSX.Element {
  const [view, pick] = useMarkFirst(props.view, props.onPick);
  // "More" is marked while its list, or a page opened from it, is showing.
  const inRow = (id: string | undefined): boolean => props.tabs.some((tab) => tab.id === id);
  const under = inRow(UNDER[view]) ? UNDER[view] : undefined;
  const moreOn = view === MORE_ID || (under === undefined && isMoreTab(view) && !inRow(view));
  const bar = useRef<HTMLDivElement>(null);
  const [more, setMore] = useState("");
  const wrap = useRef<HTMLDivElement>(null);
  useStuck(wrap);
  useSlidingMark(bar, view);
  const measure = (): void => {
    const el = bar.current;
    if (el === null) return;
    const left = el.scrollLeft > 1;
    const right = el.scrollLeft + el.clientWidth < el.scrollWidth - 1;
    setMore([left ? "left" : "", right ? "right" : ""].join(" ").trim());
  };
  useEffect(() => {
    globalThis.addEventListener("resize", measure);
    return () => globalThis.removeEventListener("resize", measure);
  }, []);
  useEffect(() => {
    const el = bar.current;
    const chosen = el?.querySelector<HTMLElement>('[aria-pressed="true"]');
    // Only the bar scrolls: scrollIntoView would move the page too.
    if (el && chosen) {
      el.scrollLeft = chosen.offsetLeft - el.offsetLeft - (el.clientWidth - chosen.offsetWidth) / 2;
    }
    measure();
  }, [view]);
  return (
    <div ref={wrap} class="otl-stick">
      <div
        ref={bar}
        class="ot-tabbar otl-tabs"
        role="group"
        aria-label="Section"
        data-more={more}
        onScroll={measure}
      >
        {props.tabs.map((tab) => (
          <button
            key={tab.id}
            type="button"
            aria-pressed={!moreOn && (under ?? view) === tab.id}
            onClick={() => pick(tab.id)}
          >
            {tab.short ?? tab.label}
          </button>
        ))}
        <button type="button" aria-pressed={moreOn} onClick={() => pick(MORE_ID)}>
          More
        </button>
      </div>
    </div>
  );
}
