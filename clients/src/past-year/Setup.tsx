/** The one set-up screen of Draft a past year. */
import type { ComponentChildren, JSX } from "preact";
import { useState } from "preact/hooks";

import type { PastYearResult } from "../core/api.gen";
import { PicksCredit } from "../site/PicksCredit";
import { place } from "../rewind/load";
import { choose, HALF_FROM, SIZES, YEARS, type Choices } from "./choices";
import { beforeLine, record, SCORING_WORDS } from "./words";

/** One row of choices with its name over it. */
function Row<T extends string | number | null>(props: {
  readonly label: string;
  readonly look: "ot-seg" | "ot-chips";
  readonly options: readonly (readonly [T, string])[];
  readonly chosen: T;
  readonly onChoose: (value: T) => void;
  readonly children?: ComponentChildren;
}): JSX.Element {
  return (
    <div class="otpy-row">
      <h2>{props.label}</h2>
      <div class={props.look} role="group" aria-label={props.label}>
        {props.options.map(([value, words]) => (
          <button
            key={String(value)}
            type="button"
            aria-pressed={value === props.chosen}
            onClick={() => props.onChoose(value)}
          >
            {words}
          </button>
        ))}
      </div>
      {props.children}
    </div>
  );
}

function Before({ before }: { readonly before: readonly PastYearResult[] }): JSX.Element | null {
  if (before.length === 0) return null;
  return (
    <details class="otpy-before">
      <summary>{beforeLine(before)}</summary>
      <ul>
        {before.map((b) => (
          <li key={b.at}>
            <b>{b.year}</b>
            <span>
              {place(b.place)} of {b.teams}
            </span>
            <span>{record(b)}</span>
          </li>
        ))}
      </ul>
    </details>
  );
}

export function Setup(props: {
  readonly first: Choices;
  readonly before: readonly PastYearResult[];
  readonly onStart: (choices: Choices) => void;
}): JSX.Element {
  const [chosen, setChosen] = useState(props.first);
  const set = (next: Partial<Choices>): void => setChosen(choose(chosen, next));
  const noHalf = chosen.year !== null && chosen.year < HALF_FROM;
  const scorings = (["ppr", "half", "std"] as const).filter((s) => !(noHalf && s === "half"));
  const spots = Array.from({ length: chosen.teams }, (_, i) => i + 1);
  return (
    <section class="ots-card otpy-setup" aria-label="Set up the draft">
      <Before before={props.before} />
      <Row
        label="Year"
        look="ot-chips"
        options={[[null, "Surprise me"], ...YEARS.map((y) => [y, String(y)] as const)]}
        chosen={chosen.year}
        onChoose={(year) => set({ year })}
      >
        {chosen.year === null && (
          <p class="otpy-note">You find out which year it was at the end.</p>
        )}
      </Row>
      <div class="otpy-rows">
        <Row
          label="Scoring"
          look="ot-seg"
          options={scorings.map((s) => [s, SCORING_WORDS[s]] as const)}
          chosen={chosen.scoring}
          onChoose={(scoring) => set({ scoring })}
        >
          {noHalf && <p class="otpy-note">Half PPR starts with {HALF_FROM}.</p>}
        </Row>
        <Row
          label="Teams"
          look="ot-seg"
          options={SIZES.map((size) => [size, String(size)] as const)}
          chosen={chosen.teams as (typeof SIZES)[number]}
          onChoose={(teams) => set({ teams })}
        />
        <div class="otpy-row">
          <h2 id="otpy-spot">Draft spot</h2>
          <select
            aria-labelledby="otpy-spot"
            value={chosen.seat}
            onChange={(e) => set({ seat: Number(e.currentTarget.value) })}
          >
            <option value={0}>Random</option>
            {spots.map((spot) => (
              <option key={spot} value={spot}>
                {spot}
              </option>
            ))}
          </select>
        </div>
      </div>
      <p class="otpy-note">
        You draft a QB, 2 RB, 2 WR, a TE, 2 FLEX and 5 for the bench. No kickers or defenses.
      </p>
      <button
        type="button"
        class="ot-btn otpy-go"
        data-kind="primary"
        onClick={() => props.onStart(chosen)}
      >
        Start the draft
      </button>
      <PicksCredit from="ffc" class="otpy-note" />
    </section>
  );
}
