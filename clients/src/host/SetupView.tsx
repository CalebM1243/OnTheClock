/** Before the draft: the teams in their order, the rounds, the lineup and the clock. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import {
  DEFAULT_LINEUP,
  type Draft,
  MAX_ROUNDS,
  MAX_TEAMS,
  MIN_TEAMS,
  newDraft,
  type Setup,
  type Spot,
  SPOTS,
  spotsOf,
} from "./model";
import { OpenFile } from "./OpenFile";

const CLOCKS: readonly (readonly [number, string])[] = [
  [0, "No clock"],
  [60, "1 minute"],
  [90, "1 minute 30"],
  [120, "2 minutes"],
  [180, "3 minutes"],
  [300, "5 minutes"],
];

interface Form {
  /** One name a line, first pick first. */
  readonly names: string;
  readonly rounds: number;
  readonly snake: boolean;
  readonly lineup: Setup["lineup"];
  readonly seconds: number;
}

const FRESH: Form = {
  names: Array.from({ length: 12 }, (_, at) => `Team ${at + 1}`).join("\n"),
  rounds: spotsOf(DEFAULT_LINEUP),
  snake: true,
  lineup: DEFAULT_LINEUP,
  seconds: 90,
};

export const teamsIn = (names: string): string[] =>
  names
    .split("\n")
    .map((name) => name.trim())
    .filter((name) => name !== "");

/** What stands in the way of starting, in words; null when nothing does. */
export function problemWith(names: string): string | null {
  const count = teamsIn(names).length;
  if (count < MIN_TEAMS) return `Name at least ${MIN_TEAMS} teams.`;
  return count > MAX_TEAMS ? `At most ${MAX_TEAMS} teams.` : null;
}

function Count(props: {
  readonly label: string;
  readonly value: number;
  readonly most: number;
  readonly onValue: (value: number) => void;
}): JSX.Element {
  return (
    <label class="oth-number">
      <span>{props.label}</span>
      <input
        type="number"
        min={0}
        max={props.most}
        value={props.value}
        onChange={(event) => {
          const value = Math.floor(Number(event.currentTarget.value));
          props.onValue(Math.min(props.most, Math.max(0, value || 0)));
        }}
      />
    </label>
  );
}

function Rules(props: { readonly form: Form; readonly set: (change: Partial<Form>) => void }) {
  const { form, set } = props;
  return (
    <>
      <div class="oth-row">
        <Count
          label="Rounds"
          value={form.rounds}
          most={MAX_ROUNDS}
          onValue={(rounds) => set({ rounds: Math.max(1, rounds) })}
        />
        <label class="oth-number">
          <span>Order</span>
          <select
            value={form.snake ? "snake" : "same"}
            onChange={(event) => set({ snake: event.currentTarget.value === "snake" })}
          >
            <option value="snake">Snake</option>
            <option value="same">The same each round</option>
          </select>
        </label>
        <label class="oth-number">
          <span>Clock</span>
          <select
            value={String(form.seconds)}
            onChange={(event) => set({ seconds: Number(event.currentTarget.value) })}
          >
            {CLOCKS.map(([seconds, label]) => (
              <option key={seconds} value={String(seconds)}>
                {label}
              </option>
            ))}
          </select>
        </label>
      </div>
      <fieldset class="oth-row">
        <legend>Lineup spots</legend>
        {SPOTS.map((spot: Spot) => (
          <Count
            key={spot}
            label={spot === "BN" ? "Bench" : spot}
            value={form.lineup[spot]}
            most={MAX_ROUNDS}
            onValue={(count) => set({ lineup: { ...form.lineup, [spot]: count } })}
          />
        ))}
      </fieldset>
    </>
  );
}

export function SetupView(props: {
  readonly now: () => number;
  readonly onStart: (draft: Draft) => void;
}): JSX.Element {
  const [form, setForm] = useState(FRESH);
  const set = (change: Partial<Form>): void => setForm((was) => ({ ...was, ...change }));
  const problem = problemWith(form.names);
  const start = (): void => {
    const { names, ...rules } = form;
    props.onStart(newDraft({ ...rules, teams: teamsIn(names) }, props.now()));
  };
  return (
    <div class="oth-setup">
      <label class="oth-names">
        <span>Teams, one a line, in draft order ({teamsIn(form.names).length})</span>
        <textarea
          rows={12}
          value={form.names}
          onInput={(event) => set({ names: event.currentTarget.value })}
        />
      </label>
      <Rules form={form} set={set} />
      <p class="oth-note">
        Kept players and traded picks go straight on the board: tap their square before the first
        pick. Auction drafts aren't here yet.
      </p>
      {problem !== null && <p role="alert">{problem}</p>}
      <div class="oth-row">
        <button
          type="button"
          class="ot-btn"
          data-kind="primary"
          disabled={problem !== null}
          onClick={start}
        >
          Start the draft
        </button>
        <OpenFile onDraft={props.onStart} />
      </div>
    </div>
  );
}
