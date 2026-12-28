/** Previous and Next in the player view, with his place in the list he was opened from. */
import type { JSX } from "preact";

import type { TapPlayer } from "./Tap";

export interface Step {
  readonly place: number;
  readonly of: number;
  /** `null` at that end of the list. */
  readonly before: TapPlayer | null;
  readonly after: TapPlayer | null;
}

/** Where `playerId` stands in the list; `null` where there is no list to step through. */
export function stepAt(list: readonly TapPlayer[], playerId: string): Step | null {
  const at = list.findIndex((p) => p.playerId === playerId);
  if (at < 0 || list.length < 2) return null;
  return {
    place: at + 1,
    of: list.length,
    before: list[at - 1] ?? null,
    after: list[at + 1] ?? null,
  };
}

/** The left and right arrow keys, where nothing under the focus has its own use for them. */
export function arrowStep(event: KeyboardEvent, step: Step | null): TapPlayer | null {
  if (step === null || event.defaultPrevented || event.altKey || event.metaKey) return null;
  if ((event.target as Element).closest("input, select, textarea") !== null) return null;
  if (event.key === "ArrowLeft") return step.before;
  return event.key === "ArrowRight" ? step.after : null;
}

export function Steps(props: {
  readonly step: Step;
  readonly onStep: (to: TapPlayer) => void;
}): JSX.Element {
  const { step, onStep } = props;
  const button = (words: string, to: TapPlayer | null): JSX.Element => (
    <button
      type="button"
      class="ot-btn otv-step"
      // Off, not gone, and still where the focus was.
      aria-disabled={to === null}
      onClick={() => to !== null && onStep(to)}
    >
      {words}
    </button>
  );
  return (
    <nav class="otv-steps" aria-label="Players in this list">
      {button("Previous", step.before)}
      <p aria-live="polite">
        {step.place} of {step.of}
      </p>
      {button("Next", step.after)}
    </nav>
  );
}
