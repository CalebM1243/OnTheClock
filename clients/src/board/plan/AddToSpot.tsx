/** "Add to plan" in an auction: pick one of the roster spots he can fill. The spots' dollars
 * stay as they are. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { fits, spotsIn, type Spot } from "../../cheatsheet/money-plan";
import type { Position } from "../../core/api.gen";
import type { TapPlayer } from "../../player/Tap";
import { browserStore } from "../../site/browser-store";
import type { LeagueSetup } from "../../site/league-setup";
import type { PlanServer } from "./load";
import { CHOICES, leagueKey } from "./model";
import { dollarsIn, playersOn, withPlayers } from "./money";
import { useMoney } from "./use-money";
import { PLAN_CHANGED, type MoneyPlan } from "./use-plan";

/** The spot offered first: the first of his own with nobody on it, then one with room. */
export function startSpot(saved: MoneyPlan | null, spots: readonly Spot[]): Spot | undefined {
  const on = (s: Spot): number => playersOn(saved, s.id).length;
  return spots.find((s) => on(s) === 0) ?? spots.find((s) => on(s) < CHOICES) ?? spots[0];
}

export function AddToSpot(props: {
  readonly player: TapPlayer;
  readonly setup: LeagueSetup;
  readonly server: PlanServer;
}): JSX.Element | null {
  const { player, setup, server } = props;
  const plan = useMoney(server, leagueKey(setup.source), browserStore());
  const [chosen, setChosen] = useState<string>();
  const { saved } = plan;
  const rounds = Object.values(setup.slots).reduce((sum, n) => sum + (n ?? 0), 0);
  const spots = spotsIn(setup.slots, rounds).filter((s) =>
    fits(s.slot, player.position as Position | null),
  );
  const holds = (s: Spot): boolean =>
    playersOn(saved, s.id).some((p) => p.playerId === player.playerId);
  const spot = spots.find((s) => s.id === chosen) ?? spots.find(holds) ?? startSpot(saved, spots);
  if (!plan.ready || player.playerId === "" || setup.rookie !== undefined || spot === undefined)
    return null;
  const players = playersOn(saved, spot.id);
  const held = holds(spot);
  const full = players.length >= CHOICES;
  const dollars = saved?.money === undefined ? {} : dollarsIn(saved);
  const add = (): void => {
    const { playerId, name, position, team } = player;
    const next = [...players, { playerId, name, position, team }];
    void plan.save(withPlayers(saved, spot.id, next)).then(() => {
      window.dispatchEvent(new Event(PLAN_CHANGED));
    });
  };
  return (
    <div class="otbp-to">
      <select
        aria-label="Roster spot to plan him for"
        value={spot.id}
        onChange={(e) => setChosen(e.currentTarget.value)}
      >
        {spots.map((s) => (
          <option key={s.id} value={s.id}>
            {s.label}
            {dollars[s.id] === undefined ? "" : `, $${dollars[s.id] ?? 1}`}
          </option>
        ))}
      </select>
      <button type="button" class="ot-btn" disabled={held || full} onClick={add}>
        {held ? "In your plan" : full ? "Spot is full" : "Add to plan"}
      </button>
      {plan.said !== "" && <p role="status">{plan.said}</p>}
    </div>
  );
}
