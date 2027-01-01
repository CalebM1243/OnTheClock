/**
 * What every League tab shows while its first answer is on the way. Some pages take
 * 10 to 15 seconds the first time (Sleeper limits how fast a league can be read), so
 * after a few seconds the line says so, instead of looking stuck. After 15 seconds, a
 * page that can ask again offers "Try again" (issue #1007): on a weak signal the first
 * request may never come back, and the page gives up on its own only at 30 seconds.
 * The sentence sits among grey shapes of what is coming (after 200 ms, so a quick answer never
 * flashes them); only the sentence is announced, politely.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { AgainButton } from "../site/AgainButton";
import { Skeleton } from "../site/Skeleton";

export const SLOW_AFTER_MS = 3000;
export const SLOW_TEXT = "The first look can take about 15 seconds.";
/** How long a wait lasts before it offers Try again. */
export const STUCK_AFTER_MS = 15_000;
export const STUCK_TEXT = "Still waiting. Your signal may be weak.";

export function Loading(props: {
  readonly children: string;
  /** Drops the waiting request and sends a new one; without it there is no button. */
  readonly onAgain?: (() => void) | undefined;
  /** The shapes drawn around the sentence: what is coming (default: a card and rows).
   * "none": the page draws its own. */
  readonly shape?: "card" | "rows" | "both" | "tab" | "none" | undefined;
  /** The page's sentence already says how long: no second time is added. */
  readonly timed?: boolean | undefined;
}): JSX.Element {
  const { onAgain } = props;
  const [slow, setSlow] = useState(false);
  const [stuck, setStuck] = useState(false);
  // Counts the taps, so the waits start over for the new request.
  const [round, setRound] = useState(0);
  const canAsk = onAgain !== undefined;
  useEffect(() => {
    setSlow(false);
    setStuck(false);
    const slowTimer = setTimeout(() => setSlow(true), SLOW_AFTER_MS);
    const stuckTimer = canAsk ? setTimeout(() => setStuck(true), STUCK_AFTER_MS) : undefined;
    return () => {
      clearTimeout(slowTimer);
      if (stuckTimer !== undefined) clearTimeout(stuckTimer);
    };
  }, [round, canAsk]);
  const again = (): void => {
    setRound((n) => n + 1);
    onAgain?.();
  };
  const sentence = (
    <p class="ots-status" role="status" data-loading tabIndex={-1}>
      {props.children}
      {stuck && canAsk ? (
        <>
          <span class="otl-slow"> {STUCK_TEXT}</span>{" "}
          <AgainButton what={props.children} onClick={again} />
        </>
      ) : (
        slow && !props.timed && <span class="otl-slow"> {SLOW_TEXT}</span>
      )}
    </p>
  );
  return (
    <div class="ots-loading">
      {props.shape === "none" ? (
        sentence
      ) : (
        <Skeleton shape={props.shape ?? "both"}>{sentence}</Skeleton>
      )}
    </div>
  );
}
