/** Which players, and how deep. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { POSITIONS } from "../board/model";
import type { Progress } from "./progress";

export const DEPTHS = [24, 50, 100] as const;

const EVERYBODY = "all";

/** "RB, top 24 · 8 answered", under "Go on". */
export const goOnWords = (round: Progress): string =>
  `${round.position ?? "Everybody"}, top ${round.start.length} · ${round.answers.length} answered`;

/** One choice of a few, drawn as things to press. */
function Choice<T extends string | number>(props: {
  readonly legend: string;
  readonly options: readonly (readonly [T, string])[];
  readonly chosen: T;
  readonly onChoose: (value: T) => void;
}): JSX.Element {
  return (
    <div class="ott-choice" role="group" aria-label={props.legend}>
      <p aria-hidden="true">{props.legend}</p>
      <div class="ot-chips">
        {props.options.map(([value, words]) => (
          <button
            key={value}
            type="button"
            aria-pressed={props.chosen === value}
            onClick={() => props.onChoose(value)}
          >
            {words}
          </button>
        ))}
      </div>
    </div>
  );
}

export function Setup(props: {
  /** False until the person's own list is read: the order starts from it. */
  readonly ready: boolean;
  readonly onStart: (position: string | null, depth: number) => void;
  /** A round left unfinished. */
  readonly goOn?: { readonly words: string; readonly onGo: () => void };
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
      {props.goOn !== undefined && (
        <div class="ott-go">
          <button type="button" class="ott-main" onClick={props.goOn.onGo}>
            Go on
          </button>
          <p class="ott-count">{props.goOn.words}</p>
          <h2>Or start over</h2>
        </div>
      )}
      <Choice
        legend="Players"
        options={[...POSITIONS.map((p) => [p, p] as const), [EVERYBODY, "Everybody"] as const]}
        chosen={position}
        onChoose={setPosition}
      />
      <Choice
        legend="How deep"
        options={DEPTHS.map((d) => [d, `Top ${d}`] as const)}
        chosen={depth}
        onChoose={setDepth}
      />
      <button type="submit" class={props.goOn ? "ot-btn" : "ott-main"} disabled={!props.ready}>
        Start
      </button>
    </form>
  );
}
