/** Grey shapes of what is coming while a page loads: a card with a figure, or rows (round
 * picture, two bars, a number). They show after 200 ms, so an answer that comes at once
 * never flashes them, pulse faintly (still when the device asks for less motion) and are
 * hidden from screen readers: the sentence under them is what is announced. */
import type { JSX } from "preact";

function Row(): JSX.Element {
  return (
    <div class="ots-skel-row">
      <span class="ots-skel-disc" />
      <span class="ots-skel-lines">
        <span class="ots-skel-bar" />
        <span class="ots-skel-bar" />
      </span>
      <span class="ots-skel-bar ots-skel-num" />
    </div>
  );
}

export function Skeleton(props: {
  /** "card": a heading bar, a figure and two lines. "rows": a card of three rows. */
  readonly shape?: "card" | "rows" | "both";
}): JSX.Element {
  const shape = props.shape ?? "both";
  return (
    <div class="ots-skel ots-skel-wait" aria-hidden="true">
      {shape !== "rows" && (
        <div class="ots-skel-card">
          <span class="ots-skel-bar ots-skel-w30" />
          <span class="ots-skel-bar ots-skel-big" />
          <span class="ots-skel-bar" />
          <span class="ots-skel-bar ots-skel-w70" />
        </div>
      )}
      {shape !== "card" && (
        <div class="ots-skel-rows">
          <Row />
          <Row />
          <Row />
        </div>
      )}
    </div>
  );
}
