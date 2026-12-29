/**
 * The row of position buttons and the search over the list. It stays under the top of the
 * screen while the list scrolls (styles.ts) and, once there, says which tier is in view.
 */
import type { JSX } from "preact";
import { useEffect, useRef } from "preact/hooks";

import type { POSITIONS, PositionFilter } from "./model";

/** A row taller than this part of the screen (very large text) scrolls away instead. */
const LARGEST_PART = 4;
/** The row's height, for jumps and focused rows to stop below it (styles.ts). */
const HEIGHT = "--otb-bar-h";

export function Toolbar(props: {
  readonly positions: readonly (typeof POSITIONS)[number][];
  readonly position: PositionFilter;
  readonly onPosition: (position: PositionFilter) => void;
  readonly query: string;
  readonly onQuery: (query: string) => void;
  /** Stands after the last position, and scrolls with them. */
  readonly after?: JSX.Element;
}): JSX.Element {
  const bar = useRef<HTMLDivElement>(null);
  const label = useRef<HTMLSpanElement>(null);
  useStuck(bar, label);
  const close = (): void => {
    props.onQuery("");
    const field = bar.current?.querySelector("input");
    field?.blur();
    bar.current?.querySelector<HTMLElement>("[data-pos][aria-pressed='true']")?.focus();
  };
  return (
    <div ref={bar} class="otb-filters">
      <div class="ot-chips otb-chips" role="group" aria-label="Position">
        {(["all", ...props.positions] as const).map((p) => (
          <button
            key={p}
            type="button"
            class="otb-chip"
            data-pos={p}
            aria-pressed={props.position === p}
            onClick={() => props.onPosition(p)}
          >
            {p === "all" ? "All" : p}
          </button>
        ))}
        {props.after}
      </div>
      <div class="otb-search" data-query={props.query === "" ? undefined : "true"}>
        <label>
          <span class="otb-search-label">Find a player or team</span>
          <input
            type="search"
            placeholder="Find a player or team"
            maxLength={40}
            value={props.query}
            onInput={(e) => props.onQuery((e.target as HTMLInputElement).value)}
          />
        </label>
        <button
          type="button"
          class="otb-close"
          aria-label="Close the search"
          // Pressing it must not first take the focus from the field, which would hide it.
          onPointerDown={(e) => e.preventDefault()}
          onClick={close}
        >
          <span aria-hidden="true">✕</span>
        </button>
      </div>
      <span ref={label} class="otb-here" aria-hidden="true" />
    </div>
  );
}

/** The tier whose card reaches under the row: the last one that starts above its foot. */
export function tierAt(section: ParentNode, foot: number): string {
  let found = "";
  for (const tier of section.querySelectorAll(".otb-tier")) {
    if (tier.getBoundingClientRect().top > foot) break;
    found = tier.querySelector(".otb-tier-badge")?.textContent ?? "";
  }
  return found;
}

/** Marks the row once it has stuck (`data-stuck`) or is too tall to stick (`data-loose`),
 * and writes the tier in view. Set on the elements themselves: a scroll draws nothing
 * again. */
function useStuck(
  bar: { readonly current: HTMLDivElement | null },
  label: { readonly current: HTMLSpanElement | null },
): void {
  useEffect(() => {
    const el = bar.current;
    const section = el?.parentElement;
    if (el === null || section === null || section === undefined) return undefined;
    const root = document.documentElement;
    const check = (): void => {
      const box = el.getBoundingClientRect();
      const stuck =
        !el.hasAttribute("data-loose") &&
        getComputedStyle(el).position === "sticky" &&
        section.getBoundingClientRect().top < 0 &&
        box.top <= 0.5;
      el.toggleAttribute("data-stuck", stuck);
      const here = label.current;
      const tier = stuck ? tierAt(section, box.bottom + 1) : "";
      if (here !== null && here.textContent !== tier) here.textContent = tier;
    };
    const resized = (): void => {
      el.toggleAttribute("data-loose", el.offsetHeight > globalThis.innerHeight / LARGEST_PART);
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
