/**
 * The one message line a screen reader listens to while drafting. It is mounted for as long
 * as the panel is, folded or open, so it is never born with its text (a live message that
 * appears already filled is often skipped). It says three things, each when it changes:
 * "You're up in N picks", "You're on the clock. Best pick: X" and "X is gone. Best pick
 * now: Y". The clock's seconds are never in it.
 */
import type { JSX, Ref } from "preact";

import type { PanelView } from "../core/view";

/** What the line says for this view; "" when there is nothing to say. */
export function spokenLine(view: PanelView): string {
  const { clock, advice } = view;
  if (clock === null) return "";
  if (clock.mode === "mine") {
    // Only the final answer: while it is provisional or for an earlier board, a name said
    // now may be taken back a moment later.
    const ready = advice.status === "ready" && advice.fresh && !advice.checking;
    const best = ready && advice.auction === null ? advice.best : null;
    return best === null ? clock.headline : `${clock.headline}. Best pick: ${best.name}`;
  }
  const parts: string[] = [];
  if (clock.mode === "waiting" && clock.headline.startsWith("You're up")) {
    parts.push(clock.headline);
  }
  if (advice.goneName !== null) {
    const now = advice.plan?.rows[0]?.name;
    parts.push(
      now === undefined
        ? `${advice.goneName} is gone`
        : `${advice.goneName} is gone. Best pick now: ${now}`,
    );
  }
  return parts.join(". ");
}

/** Screen readers only. Put it above both the folded and the open panel. */
export function SpokenLine(props: {
  readonly view: PanelView;
  readonly lineRef?: Ref<HTMLDivElement> | undefined;
}): JSX.Element {
  const { view, lineRef } = props;
  return (
    <div
      class="otc-live"
      role="status"
      data-testid="otc-live"
      {...(lineRef ? { ref: lineRef } : {})}
    >
      {spokenLine(view)}
    </div>
  );
}
