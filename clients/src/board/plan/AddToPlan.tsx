/** "Add to plan" in the player view: pick the round, or in an auction the roster spot, and he
 * goes at the end of its choices. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { TapPlayer } from "../../player/Tap";
import type { LeagueSetup } from "../../site/league-setup";
import { AddToSpotLater } from "./add-spot-later";
import type { PlanServer } from "./load";
import { CHOICES, leagueKey, planRows, roundOf, rowTitle, startRound, withRound } from "./model";
import { PLAN_CHANGED, usePlan } from "./use-plan";

export interface AddToPlanProps {
  readonly player: TapPlayer;
  readonly setup: LeagueSetup;
  readonly server: PlanServer;
  /** His usual pick, where the board says it; chooses the round offered first. */
  readonly usual?: ((playerId: string) => number | null) | undefined;
}

export function AddToPlan(props: AddToPlanProps): JSX.Element | null {
  const { player, setup, server } = props;
  if (!setup.auction) return <AddToRound {...props} />;
  return <AddToSpotLater player={player} setup={setup} server={server} />;
}

function AddToRound(props: AddToPlanProps): JSX.Element | null {
  const { player, setup, server } = props;
  const plan = usePlan(server, leagueKey(setup.source));
  const [chosen, setRound] = useState<number>();
  const { rounds } = plan;
  if (rounds === null || player.playerId === "") return null;
  const rows = planRows(setup);
  const teams = setup.leagueTeams ?? setup.teams;
  const usual = props.usual?.(player.playerId) ?? null;
  const inRound = rounds.find((r) => r.players?.some((p) => p.playerId === player.playerId));
  const round = chosen ?? inRound?.round ?? startRound(rows, rounds, usual, teams);
  const here = roundOf(rounds, round);
  const players = here.players ?? [];
  const held = players.some((p) => p.playerId === player.playerId);
  const full = players.length >= CHOICES;
  const add = (): void => {
    const { playerId, name, position, team } = player;
    const next = [...players, { playerId, name, position, team }];
    void plan.change(withRound(rounds, { ...here, players: next }), setup.slot).then(() => {
      window.dispatchEvent(new Event(PLAN_CHANGED));
    });
  };
  return (
    <div class="otbp-to">
      <select
        aria-label="Round to plan him in"
        value={String(round)}
        onChange={(e) => setRound(Number(e.currentTarget.value))}
      >
        {rows.map((row) => (
          <option key={row.round} value={String(row.round)}>
            {rowTitle(row)}
          </option>
        ))}
      </select>
      <button type="button" class="ot-btn" disabled={held || full} onClick={add}>
        {held ? "In your plan" : full ? "Round is full" : "Add to plan"}
      </button>
      {plan.said !== "" && <p role="status">{plan.said}</p>}
    </div>
  );
}
