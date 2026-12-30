/** The press that fills My plan, what it says back, and Undo. */
import type { JSX } from "preact";
import { useRef, useState } from "preact/hooks";

import { ordinal } from "../../core/ordinal";
import { fillPlan, joinedWords, type Fill } from "./fill";
import type { PlanServer } from "./load";
import { PLAN_CHANGED } from "./use-plan";

export interface Filling {
  readonly said: string;
  readonly busy: boolean;
  /** `null` while there is nothing to take back. */
  readonly undo: (() => void) | null;
  readonly add: (fill: Fill) => void;
}

const changed = (): void => void window.dispatchEvent(new Event(PLAN_CHANGED));

export function useFill(server: PlanServer): Filling {
  const [said, setSaid] = useState("");
  const [back, setBack] = useState<{ readonly run: () => Promise<string> } | null>(null);
  const [busy, setBusy] = useState(false);
  // Two presses before the page is drawn again make one save.
  const going = useRef(false);
  const work = async (job: () => Promise<void>): Promise<void> => {
    if (going.current) return;
    going.current = true;
    setBusy(true);
    await job();
    going.current = false;
    setBusy(false);
  };
  return {
    said,
    busy,
    undo:
      back === null
        ? null
        : () =>
            void work(async () => {
              const words = await back.run();
              setSaid(words);
              if (words === "Undone.") setBack(null);
              changed();
            }),
    add: (fill) =>
      void work(async () => {
        setSaid("");
        const done = await fillPlan(server, fill);
        if (!done.ok) return void setSaid(done.message);
        setSaid(joinedWords(done.joined));
        setBack(done.joined.added > 0 ? { run: done.undo } : null);
        changed();
      }),
  };
}

export function FillSaid({ filling }: { readonly filling: Filling }): JSX.Element {
  return (
    <p role="status" class="otbp-filled">
      {filling.said}{" "}
      {filling.undo !== null && (
        <button type="button" class="otb-link" disabled={filling.busy} onClick={filling.undo}>
          Undo
        </button>
      )}
    </p>
  );
}

/** Said before a draft from another spot is added. */
export const otherSpot = (drafted: number, mine: number): string | null =>
  drafted > 0 && mine > 0 && drafted !== mine
    ? `This was drafted from spot ${drafted}. You pick ${ordinal(mine)}.`
    : null;

/** One button under a result: add it to the league's plan. */
export function FillButton(props: {
  readonly server: PlanServer;
  readonly label: string;
  readonly fill: () => Fill;
  readonly warn?: string | null;
}): JSX.Element {
  const filling = useFill(props.server);
  return (
    <div class="otbp-fill">
      {props.warn ? <p>{props.warn}</p> : null}
      <button
        type="button"
        class="ot-btn"
        disabled={filling.busy}
        onClick={() => filling.add(props.fill())}
      >
        {props.label}
      </button>
      <FillSaid filling={filling} />
    </div>
  );
}
