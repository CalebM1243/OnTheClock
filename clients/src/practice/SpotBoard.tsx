/** The first rounds from the league's draft spot, beside the setup form on a computer: one
 * column a team, the pick numbers in them, yours lit. It follows the spot chosen above
 * Start. An auction has no spots, so nothing is drawn for one. */
import type { JSX } from "preact";

import type { LeagueSetup } from "../site/league-setup";
import type { SpotOffer } from "./Spot";

const ROUNDS = [1, 2, 3, 4, 5] as const;

type Draft = Pick<LeagueSetup, "teams" | "slot" | "linear">;

/** The overall number of the pick a team has in a round, going back and forth unless the order is the same
 * every round. */
export function pickAt(draft: Draft, round: number, column: number): number {
  const pick = draft.linear === true || round % 2 === 1 ? column : draft.teams + 1 - column;
  return (round - 1) * draft.teams + pick;
}

/** The league with the spot this practice starts from. */
const chosenIn = (setup: LeagueSetup, offer: SpotOffer): LeagueSetup => ({
  ...setup,
  auction: false,
  teams: offer.teams,
  slot: offer.value,
  linear: offer.linear,
});

export function SpotBoard(props: {
  readonly setup: LeagueSetup;
  /** The setup form's spot choice, while it has one: the board draws it, and a click on a
   * column chooses that spot (the form's own buttons are the way for a keyboard). */
  readonly offer?: SpotOffer | null;
}): JSX.Element | null {
  const { offer } = props;
  const choose = offer?.choose ?? null;
  const setup = offer ? chosenIn(props.setup, offer) : props.setup;
  if (setup.auction) return null;
  const { teams } = setup;
  const spot = setup.slot >= 1 && setup.slot <= teams ? setup.slot : null;
  const mine = spot === null ? [] : ROUNDS.map((round) => pickAt(setup, round, spot));
  return (
    <section class="ots-card otp-spot" aria-labelledby="otp-spot-title">
      <h2 id="otp-spot-title">
        {spot === null ? `The first rounds with ${teams} teams` : `From spot ${spot} of ${teams}`}
      </h2>
      <p>
        {spot === null
          ? (choose ? "Choose a draft spot" : "Set your draft spot in your league") +
            " to see your picks."
          : `Your picks: ${mine.join(", ")}`}
      </p>
      <div
        class="otp-spot-grid"
        aria-hidden="true"
        data-choose={choose ? "" : undefined}
        style={{ gridTemplateColumns: `repeat(${teams}, minmax(0, 1fr))` }}
      >
        {Array.from({ length: teams }, (_, i) => i + 1).map((column) => (
          <div key={column} onClick={choose ? () => choose(column) : undefined}>
            {ROUNDS.map((round) => (
              <span key={round} data-yours={column === spot}>
                {pickAt(setup, round, column)}
              </span>
            ))}
          </div>
        ))}
      </div>
    </section>
  );
}
