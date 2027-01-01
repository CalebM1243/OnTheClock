/** The one look for something that didn't load: a block for a whole page or card, a row
 * for one part of a card (#1305). The words are ours; what the server said is never shown,
 * only its status number for someone reporting it. */
import type { JSX } from "preact";
import { useContext } from "preact/hooks";

import { AgainButton } from "./AgainButton";
import { askedLately, CHECK_INTERNET, passes, useAskAgain } from "./ask-again";
import { ConnectYahoo } from "./ConnectYahoo";
import { Instead } from "./instead";
import { askBesides, useShowsFailure } from "./page-failed";
import { needsYahoo, NO_CONNECTION, OUR_SIDE, siteWhy } from "./problem-words";

export { NO_CONNECTION, OUR_SIDE };

/** The two drawings this needs (Lucide, as in Icon.tsx), kept here so a page that only
 * reports a fault doesn't carry the whole set. */
const OFFLINE =
  "M12 20h.01M8.5 16.429a5 5 0 0 1 7 0M5 12.859a10 10 0 0 1 5.17-2.69M19 12.859a10 10 0 0 0-2.007-1.523M2 8.82a15 15 0 0 1 4.177-2.643M22 8.82a15 15 0 0 0-11.288-3.764M2 2l20 20";
export const ALERT = "M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM12 8v4M12 16h.01";

export function Mark(props: { readonly d: string; readonly size: number }): JSX.Element {
  return (
    <svg
      class="ots-icon"
      width={props.size}
      height={props.size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      stroke-width="2"
      stroke-linecap="round"
      stroke-linejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <path d={props.d} />
    </svg>
  );
}

/** What a failed read says in plain words, and the status it came with. */
export function plainProblem(message: string): {
  readonly sentence: string;
  readonly code: string | null;
  readonly offline: boolean;
} {
  const status = /^Something went wrong on our side\..*\((\d{3})\)$/.exec(message);
  if (status !== null) return { sentence: OUR_SIDE, code: `Error ${status[1]}`, offline: false };
  if (message === NO_CONNECTION || message === CHECK_INTERNET)
    return { sentence: message, code: null, offline: true };
  return { sentence: message, code: null, offline: false };
}

/** A whole page or card that didn't load. */
export function Problem(props: {
  /** What didn't load, as it reads after "We couldn't load ": "this week". */
  readonly what: string;
  /** What couldn't be done to it, when it is not a read. */
  readonly verb?: "start";
  readonly message: string;
  readonly onRetry?: (() => void) | undefined;
  /** The page has nothing else to do, so "Try again" is its amber button. */
  readonly page?: boolean;
  /** The button's words, where "Try again" isn't what it does. */
  readonly button?: string | undefined;
}): JSX.Element {
  const { sentence, code, offline } = plainProblem(props.message);
  useAskAgain(props.what, passes(props.message) ? props.onRetry : undefined);
  useShowsFailure();
  const { onRetry } = props;
  const again = (): void => {
    onRetry?.();
    askBesides();
  };
  const calm = useContext(Instead)?.(props.message) ?? null;
  if (calm !== null) return calm;
  return (
    // Heard once: not again each time it asked by itself and failed.
    <div class="ots-problem" role={askedLately(props.what) ? undefined : "alert"}>
      <Mark d={offline ? OFFLINE : ALERT} size={40} />
      <h2 class="ots-problem-title">
        We couldn&apos;t {props.verb ?? "load"} {props.what}
      </h2>
      <p>{sentence}</p>
      {needsYahoo(props.message) ? (
        <ConnectYahoo />
      ) : props.onRetry === undefined ? null : (
        <AgainButton
          what={props.what}
          kind={props.page === true ? "primary" : undefined}
          onClick={again}
        >
          {props.button}
        </AgainButton>
      )}
      {code !== null && <p class="ots-problem-code">{code}</p>}
    </div>
  );
}

/** One part of a card that didn't load while the rest shows. */
export function ProblemRow(props: {
  /** The part, capitalized: "Waiver moves". */
  readonly part: string;
  /** What the failed read said, to name the site where it was one. */
  readonly message?: string | undefined;
  readonly onRetry: () => void;
  /** A side part the page does without: it says so in place (inside a polite live region
   * of the card's own) without interrupting as an alert would. */
  readonly quiet?: boolean;
}): JSX.Element {
  const why = siteWhy(props.message);
  return (
    <div class="ots-problem-row" role={props.quiet === true ? undefined : "alert"}>
      <Mark d={ALERT} size={20} />
      <span>
        {props.part} didn&apos;t load.{why === undefined ? "" : ` ${why}`}
      </span>
      <AgainButton what={props.part} kind="quiet" onClick={props.onRetry} />
    </div>
  );
}
