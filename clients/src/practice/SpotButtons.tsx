/** The draft spot on the practice setup form (#1969): one button a team, a tap to sit down,
 * and a line saying which picks the spot gets. The buttons are radios, so the keyboard has
 * one Tab stop and the arrows move and choose. */
import type { JSX } from "preact";

import { NO_SPOT } from "./Spot";
import { pickAt } from "./SpotBoard";

/** The rounds whose picks the line under the buttons names. */
const ROUNDS = [1, 2, 3, 4, 5] as const;
/** The most buttons in a row: 44 px each with 8 px between still fits a 390 px phone. */
const PER_ROW = 6;

/** What stands under the buttons while no spot is chosen. */
const noneLine = (inLeague: boolean, byHand: boolean): string =>
  byHand
    ? "Tap your spot to see your picks."
    : inLeague
      ? "Your league's order, or random if unset."
      : "You'll get a spot when the draft starts.";

export function SpotButtons(props: {
  readonly teams: number;
  readonly value: number;
  readonly grades: ReadonlyMap<number, string>;
  /** In a league, what "no spot asked" means: the league's own. */
  readonly inLeague: boolean;
  /** The order is the same every round. */
  readonly linear?: boolean | undefined;
  /** The spot of the real room is asked for: there is no random one. */
  readonly byHand?: boolean | undefined;
  /** The league's own order names the spot: it is shown, and no other can be chosen. */
  readonly fixed?: boolean | undefined;
  /** The spot saved in "Your league" (none, or 0, when it isn't known). */
  readonly saved?: number;
  readonly onChange: (slot: number) => void;
}): JSX.Element {
  const { teams, value, grades, inLeague, linear } = props;
  const saved = props.saved !== undefined && props.saved <= teams ? props.saved : NO_SPOT;
  // By hand it is the real room's spot. A league with a saved spot has no "same as league": that spot is it, marked "yours".
  const none = props.byHand
    ? null
    : inLeague
      ? saved === NO_SPOT
        ? "Same as league"
        : null
      : "Random spot";
  // Two even rows for a small league; a big one takes as many rows of six as it needs.
  const perRow = Math.min(PER_ROW, Math.ceil(teams / 2));
  const radio = (spot: number, name: string): JSX.Element => (
    <input
      type="radio"
      name="otp-spot"
      value={String(spot)}
      aria-label={name}
      checked={value === spot}
      disabled={props.fixed === true && value !== spot}
      onChange={() => props.onChange(spot)}
    />
  );
  return (
    <div class="otp-spots" role="radiogroup" aria-labelledby="otp-spots-label">
      {/* With "Random spot" or "Same as league" over the numbers the words are only read
          out: Start stays on a phone's first screen. */}
      <span class={none === null ? "otp-spots-label" : "otp-sr"} id="otp-spots-label">
        Draft spot
      </span>
      {none === null ? null : (
        <label class="otp-spots-none">
          {radio(NO_SPOT, none)}
          {none}
        </label>
      )}
      <div class="otp-spots-grid" style={{ "--per": perRow }}>
        {Array.from({ length: teams }, (_, i) => i + 1).map((spot) => {
          const grade = grades.get(spot);
          const yours = spot === saved;
          const name = [
            `Spot ${spot}`,
            yours ? "yours" : null,
            grade === undefined ? null : `last time ${grade}`,
          ]
            .filter((part) => part !== null)
            .join(", ");
          return (
            <label key={spot} data-yours={yours ? "" : undefined}>
              {radio(spot, name)}
              <b>{spot}</b>
              {grade === undefined ? null : <small aria-hidden="true">{grade}</small>}
            </label>
          );
        })}
      </div>
      <p class="otp-spots-picks" aria-live="polite">
        {value === NO_SPOT
          ? noneLine(inLeague, props.byHand === true)
          : `Your picks: ${ROUNDS.map((round) =>
              pickAt({ teams, slot: value, linear: linear === true }, round, value),
            ).join(", ")}`}
      </p>
    </div>
  );
}
