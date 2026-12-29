/** "Your plan for this round", during a draft on the website (#2712). The person's own plan,
 * read once: it is not our advice and changes none of it. */
import type { JSX } from "preact";

import type { DraftSnapshot } from "../../core/api.gen";
import type { TeamChoice } from "../../core/view";
import type { TextStore } from "../../dashboard/remembered";
import { loadSetup } from "../../site/league-setup";
import type { PlanServer } from "./load";
import { draftKey } from "./model";
export { PLAN_NOW_CSS } from "./now.styles";
import { planNow, type NowRound } from "./now";
import { useFold } from "./use-fold";
import { usePlan } from "./use-plan";

export interface PlanNowProps {
  readonly server: PlanServer;
  readonly storage: TextStore;
  readonly snapshot: DraftSnapshot;
  readonly slot: number | null;
  readonly teams: readonly TeamChoice[];
}

export function PlanNow(props: PlanNowProps): JSX.Element | null {
  const { server, storage, snapshot, slot, teams } = props;
  const plan = usePlan(server, draftKey(snapshot.context, loadSetup(storage).source));
  const [folded, fold] = useFold(storage);
  if (snapshot.status === "complete") return null;
  const shown = planNow(plan.rounds ?? [], snapshot, slot, teams);
  if (shown.length === 0) return null;
  return (
    <section class="otc-card otc-plan" aria-label="Your plan">
      <button type="button" class="otc-plan-fold" aria-expanded={!folded} onClick={fold}>
        Your plan for this round
      </button>
      {!folded && shown.map((round) => <Round key={round.round} round={round} />)}
    </section>
  );
}

function Round({ round }: { readonly round: NowRound }): JSX.Element {
  return (
    <div>
      <h3>Round {round.round}</h3>
      <ol>
        {round.players.map(({ player, takenBy, next }) => (
          <li key={player.playerId} data-next={next ? "" : undefined}>
            {takenBy === null ? <span>{player.name}</span> : <s>{player.name}</s>}
            {takenBy !== null && <small> taken by {takenBy}</small>}
            {next && <small> next</small>}
          </li>
        ))}
      </ol>
      {round.note !== "" && <p>{round.note}</p>}
    </div>
  );
}
