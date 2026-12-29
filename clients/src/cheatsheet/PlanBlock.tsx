/** My plan on the cheat sheet and its print (#2712): each round's choices, in order. */
import { createContext, type ComponentChildren, type JSX } from "preact";
import { useContext } from "preact/hooks";

import type { PlanRound } from "../core/api.gen";
import type { PlanServer } from "../board/plan/load";
import { leagueKey } from "../board/plan/model";
import { usePlan } from "../board/plan/use-plan";
import type { LeagueSetup } from "../site/league-setup";

const PlanContext = createContext<readonly PlanRound[]>([]);

export function SheetPlan(props: {
  /** The sheet's own server. */
  readonly at: Omit<PlanServer, "token">;
  readonly token: string;
  readonly setup: LeagueSetup;
  readonly children: ComponentChildren;
}): JSX.Element {
  const { serverUrl, fetch } = props.at;
  const plan = usePlan({ serverUrl, fetch, token: props.token }, leagueKey(props.setup.source));
  return <PlanContext.Provider value={plan.rounds ?? []}>{props.children}</PlanContext.Provider>;
}

export function PlanBlock(): JSX.Element | null {
  const rounds = useContext(PlanContext).filter((r) => (r.players ?? []).length > 0);
  if (rounds.length === 0) return null;
  return (
    <section class="cs-mine" data-two={rounds.length > 6 || undefined}>
      <h3>My plan</h3>
      <ol>
        {rounds.map((round) => (
          <li key={round.round}>
            <span class="cs-mine-n">R{round.round}</span>
            <strong>{(round.players ?? []).map((p) => p.name).join(", then ")}</strong>
            {round.note ? <span class="cs-mine-note">{round.note}</span> : null}
          </li>
        ))}
      </ol>
    </section>
  );
}
