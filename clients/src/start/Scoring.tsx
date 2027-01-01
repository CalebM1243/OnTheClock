/** How the league scores: the three things that move who to start. */
import type { JSX } from "preact";

import type { Choice, PassTd, Scoring as Kind, TeBonus } from "./load";

function Pick<T extends string>(props: {
  readonly label: string;
  readonly value: T;
  readonly options: readonly (readonly [T, string])[];
  readonly onPick: (value: T) => void;
}): JSX.Element {
  return (
    <label>
      {props.label}
      <select
        value={props.value}
        onChange={(event) => props.onPick((event.target as HTMLSelectElement).value as T)}
      >
        {props.options.map(([value, words]) => (
          <option key={value} value={value}>
            {words}
          </option>
        ))}
      </select>
    </label>
  );
}

export function Scoring(props: {
  readonly choice: Choice;
  readonly onChange: (next: Choice) => void;
}): JSX.Element {
  const { choice, onChange } = props;
  return (
    <section class="ots-card" aria-labelledby="ot-start-scoring">
      <h2 id="ot-start-scoring">Your scoring</h2>
      <div class="ot-start-scoring">
        <Pick<Kind>
          label="A catch"
          value={choice.scoring}
          options={[
            ["ppr", "1 point (PPR)"],
            ["half", "Half a point"],
            ["std", "Nothing (standard)"],
          ]}
          onPick={(scoring) => onChange({ ...choice, scoring })}
        />
        <Pick<PassTd>
          label="Passing touchdown"
          value={choice.passTd}
          options={[
            ["4", "4 points"],
            ["6", "6 points"],
          ]}
          onPick={(passTd) => onChange({ ...choice, passTd })}
        />
        <Pick<TeBonus>
          label="Tight end catch, extra"
          value={choice.te}
          options={[
            ["0", "None"],
            ["0.5", "Half a point"],
            ["1", "1 point"],
          ]}
          onPick={(te) => onChange({ ...choice, te })}
        />
      </div>
    </section>
  );
}
