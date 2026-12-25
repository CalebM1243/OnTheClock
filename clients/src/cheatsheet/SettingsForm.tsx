/** The cheat sheet's own settings: whose scoring its numbers use, and the lineup slot by
 * slot. The league itself (size, scoring, draft spot...) is in "Your league" above. */
import type { JSX } from "preact";

import type { SheetSettings } from "../core/api.gen";
import { type LeagueSetup, sheetSettings } from "../site/league-setup";
import { MAX_STARTERS, SHEET_SLOTS, startersIn, type Slots } from "./settings";

export function SettingsForm(props: {
  readonly setup: LeagueSetup;
  readonly onSetup: (setup: LeagueSetup) => void;
  readonly onMake: (settings: SheetSettings) => Promise<void>;
}): JSX.Element {
  const { setup, onSetup } = props;
  const slots: Slots = setup.slots;
  const starters = startersIn(slots);
  const fits = starters >= 1 && starters <= MAX_STARTERS;
  return (
    <form
      class="cs-settings"
      onSubmit={(event) => {
        event.preventDefault();
        if (fits) void props.onMake(sheetSettings(setup));
      }}
    >
      <label>
        Platform scoring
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
      {setup.slot === 0 && !setup.auction && (
        <p class="cs-hint" role="note">
          Your draft spot isn't set (above), so the sheet will be for pick 1.
        </p>
      )}
      <button type="submit" disabled={!fits}>
        Make my sheet
      </button>
    </form>
  );
}
