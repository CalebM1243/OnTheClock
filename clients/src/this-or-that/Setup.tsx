/** Which players, and how deep. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { POSITIONS } from "../board/model";

export const DEPTHS = [24, 50, 100] as const;

const EVERYBODY = "all";

export function Setup(props: {
  /** False until the person's own list is read: the order starts from it. */
  readonly ready: boolean;
  readonly onStart: (position: string | null, depth: number) => void;
}): JSX.Element {
  const [position, setPosition] = useState<string>("RB");
  const [depth, setDepth] = useState<number>(DEPTHS[0]);
  return (
    <form
      class="ott-setup"
      onSubmit={(e) => {
        e.preventDefault();
        props.onStart(position === EVERYBODY ? null : position, depth);
      }}
    >
      <label>
        Players
        <select value={position} onChange={(e) => setPosition(e.currentTarget.value)}>
          {POSITIONS.map((p) => (
            <option key={p} value={p}>
              {p}
            </option>
          ))}
          <option value={EVERYBODY}>Everybody</option>
        </select>
      </label>
      <label>
        How deep
        <select value={depth} onChange={(e) => setDepth(Number(e.currentTarget.value))}>
          {DEPTHS.map((d) => (
            <option key={d} value={d}>{`Top ${d}`}</option>
          ))}
        </select>
      </label>
      <button type="submit" class="ott-main" disabled={!props.ready}>
        Start
      </button>
    </form>
  );
}
