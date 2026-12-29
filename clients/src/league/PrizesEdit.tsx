/** Editing a league's prizes and who has paid (issue #2207). */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { PrizeSetup, PrizesOut } from "../core/api.gen";
import { TeamDisc } from "../site/TeamDisc";
import { CURRENCIES, formOf, PLACES, setupOf, type Currency, type Form } from "./prizes-form";
import { KINDS, nameOf, PRIZE } from "./prizes-words";

type Change = (change: Partial<Form>) => void;

interface PartProps {
  readonly prizes: PrizesOut;
  readonly form: Form;
  readonly change: Change;
}

function Amounts({ form, change }: PartProps): JSX.Element {
  return (
    <fieldset>
      <legend>Prizes (leave empty for none)</legend>
      <label class="otpz-field">
        Currency
        <select
          value={form.currency}
          onChange={(e) => change({ currency: e.currentTarget.value as Currency })}
        >
          {CURRENCIES.map((sign) => (
            <option key={sign} value={sign}>
              {sign}
            </option>
          ))}
        </select>
      </label>
      {KINDS.map((kind) => (
        <label key={kind} class="otpz-field">
          {PRIZE[kind]}
          <input
            type="number"
            inputMode="numeric"
            min="0"
            step="1"
            value={form.amounts[kind] ?? ""}
            onInput={(e) => change({ amounts: { ...form.amounts, [kind]: e.currentTarget.value } })}
          />
        </label>
      ))}
      <label class="otpz-check">
        <input
          type="checkbox"
          checked={form.playoffWeeks}
          onChange={() => change({ playoffWeeks: !form.playoffWeeks })}
        />
        Weekly prize in playoff weeks too
      </label>
    </fieldset>
  );
}

function Paid({ prizes, form, change }: PartProps): JSX.Element {
  const toggle = (team: number): void => {
    const paid = new Set(form.paid);
    if (!paid.delete(team)) paid.add(team);
    change({ paid });
  };
  return (
    <fieldset>
      <legend>Who has paid</legend>
      <label class="otpz-field">
        Entry fee
        <input
          type="number"
          inputMode="numeric"
          min="0"
          step="1"
          value={form.fee}
          onInput={(e) => change({ fee: e.currentTarget.value })}
        />
      </label>
      <div class="otpz-paid">
        {prizes.teams.map((team) => (
          <label key={team} class="otpz-check">
            <input type="checkbox" checked={form.paid.has(team)} onChange={() => toggle(team)} />
            <TeamDisc team={team} name={nameOf(prizes, team)} size="s" />
            {nameOf(prizes, team)}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

/** Where the platform doesn't say who finished where. */
function Finish({ prizes, form, change }: PartProps): JSX.Element {
  return (
    <fieldset class="otpz-finish">
      <legend>Who finished where</legend>
      {PLACES.map((place) => (
        <label key={place} class="otpz-field">
          {PRIZE[place]}
          <select
            value={String(form.finish[place] ?? "")}
            onChange={(e) => {
              const value = e.currentTarget.value;
              const rest = Object.fromEntries(
                Object.entries(form.finish).filter(([key]) => key !== place),
              );
              change({ finish: value === "" ? rest : { ...rest, [place]: Number(value) } });
            }}
          >
            <option value="">Not decided yet</option>
            {prizes.teams.map((team) => (
              <option key={team} value={String(team)}>
                {nameOf(prizes, team)}
              </option>
            ))}
          </select>
        </label>
      ))}
    </fieldset>
  );
}

export function PrizesEdit(props: {
  readonly prizes: PrizesOut;
  readonly saving: boolean;
  readonly problem: string | null;
  readonly onSave: (setup: PrizeSetup) => void;
  /** None until something is saved: there is no page to go back to. */
  readonly onCancel: (() => void) | null;
}): JSX.Element {
  const { prizes } = props;
  const [form, setForm] = useState(() => formOf(prizes));
  const change: Change = (part) => setForm((now) => ({ ...now, ...part }));
  const parts = { prizes, form, change };
  return (
    <form
      class="otpz-form"
      onSubmit={(e) => {
        e.preventDefault();
        props.onSave(setupOf(form));
      }}
    >
      <Amounts {...parts} />
      <Paid {...parts} />
      {!prizes.finishKnown && <Finish {...parts} />}
      {props.problem !== null && <p role="alert">{props.problem}</p>}
      <div class="otpz-actions">
        <button type="submit" class="ot-btn" data-kind="primary" disabled={props.saving}>
          {props.saving ? "Saving…" : "Save"}
        </button>
        {props.onCancel !== null && (
          <button type="button" class="ot-btn" onClick={props.onCancel}>
            Cancel
          </button>
        )}
      </div>
    </form>
  );
}
