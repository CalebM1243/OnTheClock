/** The League page's section buttons: the main pages and a "More" button that opens the
 * list of the rest. They fit a 360 px phone; if a narrower screen needs it, the row scrolls
 * sideways with an edge fade, and the chosen one is kept in view. */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import { MORE_ID } from "./MoreList";
import { isMoreTab } from "./tabs";
import type { LeagueTab } from "./types";

export function TabBar(props: {
  readonly tabs: readonly LeagueTab[];
  readonly view: string;
  readonly onPick: (id: string) => void;
}): JSX.Element {
  // "More" is marked while its list, or a page opened from it, is showing.
  const moreOn = props.view === MORE_ID || isMoreTab(props.view);
  const bar = useRef<HTMLDivElement>(null);
  const [more, setMore] = useState("");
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
  }, [props.view]);
  return (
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
          aria-pressed={!moreOn && props.view === tab.id}
          onClick={() => props.onPick(tab.id)}
        >
          {tab.short ?? tab.label}
        </button>
      ))}
      <button type="button" aria-pressed={moreOn} onClick={() => props.onPick(MORE_ID)}>
        More
      </button>
    </div>
  );
}
