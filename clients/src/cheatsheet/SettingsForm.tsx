/** The cheat sheet's league settings form: for an ESPN league (or any league whose
 * draft room can't be read yet), the size, lineup, scoring and the person's pick. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { EspnLeagueKept, SheetSettings } from "../core/api.gen";
import {
  cleanSettings,
  fromEspnLeague,
  MAX_STARTERS,
  SHEET_SLOTS,
  startersIn,
  type Slots,
} from "./settings";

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
  const slots: Slots = s.slots ?? {};
  const starters = startersIn(slots);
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
      <NumberField
        label="TE premium (per catch)"
        field="tePremium"
        value={s.tePremium}
        min={0}
        max={2}
        step={0.25}
        set={set}
      />
      <fieldset class="cs-slots">
        <legend>
          Lineup and bench{" "}
          <small>
            ({starters} starters{starters < 1 || starters > MAX_STARTERS ? ": use 1 to 20" : ""})
          </small>
        </legend>
        {SHEET_SLOTS.map(([slot, label]) => (
          <label key={slot}>
            {label}
            <input
              type="number"
              inputMode="numeric"
              min={0}
              max={slot === "BN" ? 30 : 10}
              value={slots[slot] ?? 0}
              onInput={(e) =>
                set("slots", { ...slots, [slot]: Number((e.target as HTMLInputElement).value) })
              }
            />
          </label>
        ))}
      </fieldset>
    </>
  );
}

function EspnFill(props: {
  readonly leagues: readonly EspnLeagueKept[];
  readonly onFill: (league: EspnLeagueKept) => void;
}): JSX.Element | null {
  const usable = props.leagues.filter((l) => l.teams !== null || Object.keys(l.slots).length > 0);
  if (usable.length === 0) return null;
  return (
    <div class="cs-fill">
      <p>The extension has read your ESPN league. Fill in its size and lineup:</p>
      {usable.map((league) => (
        <button type="button" key={league.leagueId} onClick={() => props.onFill(league)}>
          Use ESPN league {league.leagueId} ({league.season}
          {league.teams !== null ? `, ${league.teams} teams` : ""})
        </button>
      ))}
    </div>
  );
}

export function SettingsForm(props: {
  readonly initial: SheetSettings;
  readonly onMake: (settings: SheetSettings) => Promise<void>;
  readonly espnLeagues?: readonly EspnLeagueKept[];
}): JSX.Element {
  const [s, setS] = useState(props.initial);
  // Kept as typed: cleaned (in range, slot one of the teams) only when sent.
  const set = (field: Field, value: unknown): void => setS({ ...s, [field]: value });
  const yesNo = (value: boolean): "yes" | "no" => (value ? "yes" : "no");
  const starters = startersIn(s.slots ?? {});
  const fits = starters >= 1 && starters <= MAX_STARTERS;
  return (
    <form
      class="cs-settings"
      onSubmit={(event) => {
        event.preventDefault();
        if (fits) void props.onMake(cleanSettings(s));
      }}
    >
      <EspnFill
        leagues={props.espnLeagues ?? []}
        onFill={(league) => setS(fromEspnLeague(s, league))}
      />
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
      <button type="submit" disabled={!fits}>
        Make my sheet
      </button>
    </form>
  );
}
