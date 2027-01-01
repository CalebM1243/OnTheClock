/** Grey shapes of what is coming while a page loads: a card with a figure, or rows (round
 * picture, two bars, a number). They show after 200 ms, so an answer that comes at once
 * never flashes them, pulse faintly (still when the device asks for less motion) and are
 * hidden from screen readers. The waiting sentence sits in the first card, as its first
 * line: it is what is announced. */
import type { ComponentChildren, JSX } from "preact";
import { useLayoutEffect, useRef } from "preact/hooks";

/** The page's first screen shows its shapes at once (scripts/first-screen-plugin.mjs), and so
 * do the first waits of the app that takes over from it: a page may wait for its league and
 * then for its week, and the shapes must not blink between the two. Once a second has passed
 * without any, every later wait has its 200 ms. */
const SETTLED_MS = 1000;
let settling: ReturnType<typeof setTimeout> | undefined;

function shapesShown(shapes: HTMLElement | null): () => void {
  clearTimeout(settling);
  // All shapes pulse in one beat, also those that take over from the first screen's.
  for (const moving of shapes?.getAnimations?.({ subtree: true }) ?? [])
    if ((moving as CSSAnimation).animationName === "ots-skel-pulse") moving.startTime = 0;
  return () => {
    clearTimeout(settling);
    const { style } = document.documentElement;
    settling = setTimeout(() => {
      style.setProperty("--skel-wait", "200ms");
    }, SETTLED_MS);
  };
}

function Row(): JSX.Element {
  return (
    <div class="ots-skel-row" aria-hidden="true">
      <span class="ots-skel-disc" />
      <span class="ots-skel-lines">
        <span class="ots-skel-bar" />
        <span class="ots-skel-bar" />
      </span>
      <span class="ots-skel-bar ots-skel-num" />
    </div>
  );
}

function Bar({ kind = "" }: { readonly kind?: string }): JSX.Element {
  return <span class={`ots-skel-bar ${kind}`.trim()} aria-hidden="true" />;
}

export function Skeleton(props: {
  /** "card": a heading bar, a figure and two lines. "rows": a card of three rows. "tab": both,
   * for a League tab, whose styles add the second column of a laptop (league/styles.ts). */
  readonly shape?: "card" | "rows" | "both" | "tab";
  /** The waiting sentence. */
  readonly children?: ComponentChildren;
}): JSX.Element {
  const shape = props.shape ?? "both";
  const shapes = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => shapesShown(shapes.current), []);
  return (
    <div class={`ots-skel ots-skel-wait${shape === "tab" ? " ots-skel-tab" : ""}`} ref={shapes}>
      {shape === "tab" && <span class="ots-skel-news" aria-hidden="true" />}
      {shape !== "rows" && (
        <div class="ots-skel-card">
          {props.children}
          <Bar kind="ots-skel-w30" />
          <Bar kind="ots-skel-big" />
          <Bar />
          <Bar kind="ots-skel-w70" />
        </div>
      )}
      {shape !== "card" && (
        <div class="ots-skel-rows">
          {shape === "rows" && props.children}
          <Row />
          <Row />
          <Row />
        </div>
      )}
    </div>
  );
}
