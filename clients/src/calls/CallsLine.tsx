/** Over a list that counts the person's own calls (#3111): how many, and a way to see it
 * without them for this look. */
import type { JSX } from "preact";

import type { CallsOver } from "../core/api.gen";

const calls = (n: number): string => (n === 1 ? "1 call" : `${n} calls`);

export function CallsLine(props: {
  /** How many count in the list. */
  readonly count: number;
  /** The person left them out. */
  readonly off: boolean;
  readonly onSwitch: (off: boolean) => void;
  readonly class?: string;
  /** The button's own class. */
  readonly button?: string;
}): JSX.Element | null {
  const { count, off, button = "otb-link" } = props;
  if (count === 0 && !off) return null;
  const counted =
    count === 1
      ? "Your own call on 1 player counts here."
      : `${count} of your own calls count here.`;
  return (
    <p class={props.class}>
      {off ? "Your own calls are left out." : counted}{" "}
      <button type="button" class={button} onClick={() => props.onSwitch(!off)}>
        {off ? "Count them" : "Show without"}
      </button>
    </p>
  );
}

/** Calls that no longer count: this season has started, or they were for one gone by. */
export function CallsOverLine(props: {
  readonly over: CallsOver | undefined;
  readonly onGotIt: () => void;
  readonly class?: string;
}): JSX.Element | null {
  const { over } = props;
  if (over === undefined) return null;
  if (!over.gone)
    return (
      <p class={props.class}>
        The {over.season} season has started, so your {calls(over.count)} no longer{" "}
        {over.count === 1 ? "counts" : "count"}.
      </p>
    );
  return (
    <p class={props.class}>
      Your {calls(over.count)} for {over.season} {over.count === 1 ? "is" : "are"} gone: a call
      lasts one season.{" "}
      <button type="button" class="otb-link" onClick={props.onGotIt}>
        Got it
      </button>
    </p>
  );
}
