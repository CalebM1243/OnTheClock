/** "Your plan for this round", during a draft on the website (#2712). The person's own plan,
 * read once: it is not our advice and changes none of it. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { DraftSnapshot } from "../../core/api.gen";
import type { TeamChoice } from "../../core/view";
import type { TextStore } from "../../dashboard/remembered";
import { loadSetup } from "../../site/league-setup";
import type { PlanServer } from "./load";
import { leagueKey } from "./model";
import { planNow, type NowRound } from "./now";
import { usePlan } from "./use-plan";

const FOLDED = "ot:plan-folded";

export const PLAN_NOW_CSS = `
.otc-plan h3 { margin: 0; font-size: var(--ot-text-sm); }
.otc-plan ol { margin: 0; padding-left: 1.4em; }
.otc-plan li[data-next] > span { font-weight: 700; }
.otc-plan p { margin: 4px 0 0; }
.otc-plan-fold { background: none; border: 0; padding: 0; min-height: 44px; color: inherit; font: inherit; font-weight: 700; text-align: left; cursor: pointer; }
`;

export interface PlanNowProps {
  readonly server: PlanServer;
  readonly storage: TextStore;
  readonly snapshot: DraftSnapshot;
  readonly slot: number | null;
  readonly teams: readonly TeamChoice[];
}

/** The draft's own league; a practice draft has none, so the one chosen on this site. */
function keyOf(snapshot: DraftSnapshot, storage: TextStore): string {
  const { leagueId, platform } = snapshot.context;
  return leagueId ? `${platform}:${leagueId}` : leagueKey(loadSetup(storage).source);
}

export function PlanNow(props: PlanNowProps): JSX.Element | null {
  const { server, storage, snapshot, slot, teams } = props;
  const plan = usePlan(server, keyOf(snapshot, storage));
  const [folded, setFolded] = useState(() => storage.getItem(FOLDED) === "1");
  if (snapshot.context.settings.draftType === "auction" || snapshot.status === "complete")
    return null;
  const shown = planNow(plan.rounds ?? [], snapshot, slot, teams);
  if (shown.length === 0) return null;
  const fold = (): void => {
    setFolded(!folded);
    try {
      storage.setItem(FOLDED, folded ? "0" : "1");
    } catch {
      // Not remembered, then.
    }
  };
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
