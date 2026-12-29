/**
 * The one message line a screen reader listens to while drafting. It is mounted for as long
 * as the panel is, folded or open, so it is never born with its text (a live message that
 * appears already filled is often skipped). It says, each when it changes: "You're up in N
 * picks", "You're on the clock. Best pick: X", "You took X", "X is gone. Best pick now: Y", and that a
 * draft has not started, is paused or is over, and in an auction "You got X". The clock's
 * seconds are never in it.
 */
import type { JSX, Ref } from "preact";

import type { ClockView, PanelView } from "../core/view";

/** Whether the clock's own words are news: how far off the turn is, or a draft that has not
 * started, has stopped or is over. Not who else is picking or nominating, at every pick. */
function saysHeadline(clock: ClockView): boolean {
  if (clock.mode === "waiting") return clock.headline.startsWith("You're up");
  if (clock.mode === "noOrder") return clock.won === true || clock.headline === "Draft paused";
  return clock.mode !== "mine";
}

/** What is said with "You're on the clock": only the final answer, since a name said while
 * it is provisional, or for an earlier board, may be taken back a moment later. */
function yourAnswer(advice: PanelView["advice"]): string | null {
  if (advice.status !== "ready" || !advice.fresh || advice.checking) return null;
  if (advice.defendersLead) return advice.fillDefenders;
  return advice.auction !== null || advice.best === null ? null : `Best pick: ${advice.best.name}`;
}

/** What the line says for this view; "" when there is nothing to say. */
export function spokenLine(view: PanelView): string {
  const { clock, advice } = view;
  if (clock === null) return "";
  if (clock.mode === "mine") {
    const answer = yourAnswer(advice);
    return answer === null ? clock.headline : `${clock.headline}. ${answer}`;
  }
  const parts: string[] = [];
  // Its own sentences, whose last full stop the join below would double.
  if (advice.landed !== null) parts.push(advice.landed.spoken.replace(/\.$/, ""));
  if (saysHeadline(clock)) parts.push(clock.headline);
  if (advice.goneName !== null) {
    // The advice's first, also when he has no row in the short list.
    const now = advice.plan === null || advice.defendersLead ? undefined : advice.listed[0]?.name;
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
