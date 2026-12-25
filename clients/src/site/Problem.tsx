/** The one look for something that didn't load: a block for a whole page or card, a row
 * for one part of a card (#1305). The words are ours; what the server said is never shown,
 * only its status number for someone reporting it. */
import type { JSX } from "preact";

import { NO_CONNECTION, OUR_SIDE } from "./problem-words";

export { NO_CONNECTION, OUR_SIDE };

/** The two drawings this needs (Lucide, as in Icon.tsx), kept here so a page that only
 * reports a fault doesn't carry the whole set. */
const OFFLINE =
  "M12 20h.01M8.5 16.429a5 5 0 0 1 7 0M5 12.859a10 10 0 0 1 5.17-2.69M19 12.859a10 10 0 0 0-2.007-1.523M2 8.82a15 15 0 0 1 4.177-2.643M22 8.82a15 15 0 0 0-11.288-3.764M2 2l20 20";
const ALERT = "M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM12 8v4M12 16h.01";

function Mark(props: { readonly d: string; readonly size: number }): JSX.Element {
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
  const status = /^The server answered (\d{3})\b/.exec(message);
  if (status !== null) return { sentence: OUR_SIDE, code: `Error ${status[1]}`, offline: false };
  if (message.startsWith("Couldn't reach the server"))
    return { sentence: NO_CONNECTION, code: null, offline: true };
  if (message.startsWith("The server's answer")) {
    return { sentence: OUR_SIDE, code: null, offline: false };
  }
  return { sentence: message, code: null, offline: false };
}

/** A whole page or card that didn't load. */
export function Problem(props: {
  /** What didn't load, as it reads after "We couldn't load ": "this week". */
  readonly what: string;
  readonly message: string;
  readonly onRetry?: (() => void) | undefined;
  /** The page has nothing else to do, so "Try again" is its amber button. */
  readonly page?: boolean;
}): JSX.Element {
  const { sentence, code, offline } = plainProblem(props.message);
  return (
    <div class="ots-problem" role="alert">
      <Mark d={offline ? OFFLINE : ALERT} size={40} />
      <h2 class="ots-problem-title">We couldn&apos;t load {props.what}</h2>
      <p>{sentence}</p>
      {props.onRetry !== undefined && (
        <button
          type="button"
          class="ot-btn"
          data-kind={props.page === true ? "primary" : undefined}
          onClick={props.onRetry}
        >
          Try again
        </button>
      )}
      {code !== null && <p class="ots-problem-code">{code}</p>}
    </div>
  );
}

/** One part of a card that didn't load while the rest shows. */
export function ProblemRow(props: {
  /** The part, capitalized: "Waiver moves". */
  readonly part: string;
  readonly onRetry: () => void;
}): JSX.Element {
  return (
    <div class="ots-problem-row" role="alert">
      <Mark d={ALERT} size={20} />
      <span>{props.part} didn&apos;t load.</span>
      <button type="button" class="ot-btn" data-kind="quiet" onClick={props.onRetry}>
        Try again
      </button>
    </div>
  );
}
