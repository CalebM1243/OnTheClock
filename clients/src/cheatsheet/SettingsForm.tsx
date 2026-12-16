/** The cheat sheet's league settings form: for an ESPN league (or any league whose
 * draft room can't be read yet), the size, lineup, scoring and the person's pick. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { SheetSettings } from "../core/api.gen";
import { cleanSettings } from "./settings";

type Field = keyof SheetSettings;

function NumberField(props: {
  readonly label: string;
  readonly field: Field;
  readonly value: number;
  readonly min: number;
  readonly max: number;
  readonly step?: number;
  readonly set: (field: Field, value: unknown) => void;
}): JSX.Element {
  return (
    <label>
      {props.label}
      <input
        type="number"
        inputMode="decimal"
        min={props.min}
        max={props.max}
        step={props.step ?? 1}
        value={props.value}
        onInput={(e) => props.set(props.field, Number((e.target as HTMLInputElement).value))}
      />
    </label>
  );
}

function Choice<T extends string>(props: {
  readonly label: string;
  readonly field: Field;
  readonly value: T;
  readonly options: readonly (readonly [T, string])[];
  readonly set: (field: Field, value: unknown) => void;
}): JSX.Element {
  return (
    <label>
      {props.label}
      <select
        value={props.value}
        onChange={(e) => props.set(props.field, (e.target as HTMLSelectElement).value)}
      >
        {props.options.map(([value, text]) => (
          <option key={value} value={value}>
            {text}
          </option>
        ))}
      </select>
    </label>
  );
}

function LineupFields(props: {
  readonly s: SheetSettings;
  readonly set: (field: Field, value: unknown) => void;
}): JSX.Element {
  const { s, set } = props;
  const yesNo = (value: boolean): "yes" | "no" => (value ? "yes" : "no");
  return (
    <>
      <Choice
        label="Receptions"
        field="scoring"
        value={s.scoring}
        options={[
          ["ppr", "PPR (1 point)"],
          ["half", "Half PPR"],
          ["std", "Standard (none)"],
        ]}
        set={set}
      />
      <Choice
        label="Quarterbacks"
        field="lineup"
        value={s.lineup}
        options={[
          ["1qb", "One QB"],
          ["sf", "Superflex"],
          ["2qb", "Two QBs"],
        ]}
        set={set}
      />
      <NumberField label="Flex spots" field="flex" value={s.flex} min={0} max={3} set={set} />
      <NumberField label="Bench spots" field="bench" value={s.bench} min={0} max={30} set={set} />
      <Choice
        label="Kicker"
        field="kicker"
        value={yesNo(s.kicker)}
        options={[
          ["yes", "Yes"],
          ["no", "No"],
        ]}
        set={(field, value) => set(field, value === "yes")}
      />
      <NumberField
        label="TE premium (per catch)"
        field="tePremium"
        value={s.tePremium}
        min={0}
        max={2}
        step={0.25}
        set={set}
      />
    </>
  );
}

export function SettingsForm(props: {
  readonly initial: SheetSettings;
  readonly onMake: (settings: SheetSettings) => Promise<void>;
}): JSX.Element {
  const [s, setS] = useState(props.initial);
  // Kept as typed: cleaned (in range, slot one of the teams) only when sent.
  const set = (field: Field, value: unknown): void => setS({ ...s, [field]: value });
  const yesNo = (value: boolean): "yes" | "no" => (value ? "yes" : "no");
  return (
    <form
      class="cs-settings"
      onSubmit={(event) => {
        event.preventDefault();
        void props.onMake(cleanSettings(s));
      }}
    >
      <Choice
        label="Platform scoring"
        field="platform"
        value={s.platform}
        options={[
          ["espn", "ESPN"],
          ["sleeper", "Sleeper"],
        ]}
        set={set}
      />
      <Choice
        label="Draft type"
        field="auction"
        value={yesNo(s.auction)}
        options={[
          ["no", "Snake"],
          ["yes", "Auction ($200)"],
        ]}
        set={(field, value) => set(field, value === "yes")}
      />
      <NumberField label="Teams" field="teams" value={s.teams} min={2} max={16} set={set} />
      <NumberField
        label="Your pick (draft slot)"
        field="slot"
        value={s.slot}
        min={1}
        max={16}
        set={set}
      />
      <LineupFields s={s} set={set} />
      <button type="submit">Make my sheet</button>
    </form>
  );
}
