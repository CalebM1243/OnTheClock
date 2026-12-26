/** The cheat sheet's own settings: whose scoring its numbers use, and the lineup slot by
 * slot. The league itself (size, scoring, draft spot...) is in "Your league" above. */
import type { ComponentChildren, JSX } from "preact";
import { useState } from "preact/hooks";

import type { SheetSettings } from "../core/api.gen";
import { benchOf, sheetSettings, type LeagueSetup } from "../site/league-setup";
import { MAX_STARTERS, SHEET_SLOTS, startersIn, type Slots } from "./settings";

/** The line under the league's row: what the sheet uses that the row doesn't say. */
export function usedLine(setup: LeagueSetup): string {
  const { rookie } = setup;
  if (rookie !== undefined) return `${rookie.rounds} rounds, rookies only`;
  const bench = benchOf(setup.slots);
  const rounds = startersIn(setup.slots) + bench;
  return [...(setup.auction ? [] : [`${rounds} rounds`]), `${bench} bench`].join(", ");
}

/** The draft spot, when nobody has said it: the same list as Practice. */
function SpotPicker(props: {
  readonly setup: LeagueSetup;
  readonly onSetup: (setup: LeagueSetup) => void;
}): JSX.Element | null {
  const { setup, onSetup } = props;
  // Kept on the page once shown, so a wrong tap can be taken back.
  const [asked] = useState(setup.slot === 0);
  if (setup.auction || (!asked && setup.slot !== 0)) return null;
  return (
    <label class="cs-spot">
      Draft spot
      <select
        value={String(setup.slot)}
        onChange={(e) => onSetup({ ...setup, slot: Number(e.currentTarget.value) })}
      >
        <option value="0">Not set yet</option>
        {Array.from({ length: setup.teams }, (_, i) => (
          <option key={i + 1} value={String(i + 1)}>
            Spot {i + 1}
          </option>
        ))}
      </select>
    </label>
  );
}

export function SettingsForm(props: {
  readonly setup: LeagueSetup;
  readonly onSetup: (setup: LeagueSetup) => void;
  readonly onMake: (settings: SheetSettings) => Promise<void>;
  /** With a league chosen the settings are folded away under "Change settings", with
   * what else goes there (the choice of a Sleeper draft). */
  readonly folded?: ComponentChildren;
}): JSX.Element {
  const { setup, onSetup, folded } = props;
  const starters = startersIn(setup.slots);
  const fits = starters >= 1 && starters <= MAX_STARTERS;
  const fields = <Fields setup={setup} onSetup={onSetup} starters={starters} />;
  const make = (
    <>
      <SpotPicker setup={setup} onSetup={onSetup} />
      <button type="submit" class="cs-make" disabled={!fits}>
        Make my sheet
      </button>
    </>
  );
  return (
    <form
      class="cs-settings"
      onSubmit={(event) => {
        event.preventDefault();
        if (fits) void props.onMake(sheetSettings(setup));
      }}
    >
      {folded === undefined ? (
        <>
          {fields}
          {make}
        </>
      ) : (
        <>
          <p class="cs-used">{usedLine(setup)}</p>
          {make}
          <details class="cs-fold" open={fits ? undefined : true}>
            <summary>Change settings</summary>
            <div class="cs-settings">
              {folded}
              {fields}
            </div>
          </details>
        </>
      )}
    </form>
  );
}

function Fields(props: {
  readonly setup: LeagueSetup;
  readonly onSetup: (setup: LeagueSetup) => void;
  readonly starters: number;
}): JSX.Element {
  const { setup, onSetup, starters } = props;
  const slots: Slots = setup.slots;
  return (
    <>
      <label>
        Your league is on
        <select
          value={setup.platform}
          onChange={(e) =>
            onSetup({
              ...setup,
              platform: e.currentTarget.value === "sleeper" ? "sleeper" : "espn",
            })
          }
        >
          <option value="espn">ESPN</option>
          <option value="sleeper">Sleeper</option>
        </select>
      </label>
      <fieldset class="cs-slots">
        <legend>
          Lineup and bench{" "}
          <small>
            ({starters} starters{starters < 1 || starters > MAX_STARTERS ? ": use 1 to 20" : ""})
          </small>
        </legend>
        {SHEET_SLOTS.map(([slot, label]) => (
          <label
            key={slot}
            class="ot-hue"
            data-pos={slot}
            data-none={(slots[slot] ?? 0) === 0 || undefined}
          >
            {label}
            <input
              type="number"
              inputMode="numeric"
              min={0}
              max={slot === "BN" ? 30 : 10}
              value={slots[slot] ?? 0}
              onInput={(e) =>
                onSetup({
                  ...setup,
                  formatRead: true,
                  slots: { ...slots, [slot]: Number(e.currentTarget.value) },
                })
              }
            />
          </label>
        ))}
      </fieldset>
    </>
  );
}
