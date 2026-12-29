/** My plan (#2712): for each round, whom the person hopes to take and who comes next. It is
 * their own writing, shown back to them: nothing here is advice. */
import type { JSX } from "preact";
import { useContext, useMemo } from "preact/hooks";

import type { BoardOut, BoardPlayer, PlanRound } from "../../core/api.gen";
import { listTag } from "../../core/my-list";
import type { LeagueSetup } from "../../site/league-setup";
import type { TextStore } from "../../dashboard/remembered";
import { DraftSpotContext } from "../DraftOrder";
import { MoneyLater } from "../plan-later";
import type { NoteActions } from "../views";
import type { PlanServer } from "./load";
import {
  allPlanned,
  CHOICES,
  leagueKey,
  likelyFor,
  planRows,
  spotWords,
  summary,
  withRound,
  type PlanRow,
} from "./model";
import { Round } from "./Round";
import { useOwnPicks } from "./use-own-picks";
import { usePlan } from "./use-plan";

export interface PlanViewProps {
  readonly board: BoardOut;
  readonly setup: LeagueSetup;
  readonly notes: NoteActions;
  readonly server: PlanServer;
  readonly storage: TextStore;
}

export function PlanView(props: PlanViewProps): JSX.Element {
  const { board, setup, notes, server, storage } = props;
  const list = useMemo(
    () => board.players.filter((p) => listTag(notes.byId, p.playerId) !== null),
    [board, notes.byId],
  );
  return (
    <section class="ots-card otb-section" data-plain="true" aria-labelledby="otbp-title">
      <h2 id="otbp-title">My plan</h2>
      {setup.auction ? (
        <MoneyLater
          players={board.players}
          list={list}
          setup={setup}
          server={server}
          storage={storage}
        />
      ) : (
        <SnakePlan {...props} list={list} />
      )}
    </section>
  );
}

function SnakePlan(props: PlanViewProps & { readonly list: readonly BoardPlayer[] }): JSX.Element {
  const { board, setup, server, list } = props;
  const plan = usePlan(server, leagueKey(setup.source));
  const own = useOwnPicks(setup, server, props.storage);
  const rows = useMemo(() => planRows(setup, own), [setup, own]);
  const { rounds } = plan;
  const spot = useContext(DraftSpotContext);
  const setSpot = spot?.setSpot;
  const moved = spotWords(plan.madeFor, setup.slot);
  return (
    <>
      <p>
        Your own plan: up to {CHOICES} players a round, first choice first. It changes no advice.
      </p>
      {setup.slot === 0 && (
        <p>
          Your pick numbers show here once your draft spot is set.{" "}
          {setSpot === undefined ? null : (
            <button type="button" class="otb-link" onClick={setSpot}>
              Set your spot
            </button>
          )}
        </p>
      )}
      {moved !== null && <p>{moved} The plan stays.</p>}
      <p role="status" class="otd-problem">
        {plan.said}
      </p>
      {rounds === null ? (
        plan.said === "" && <p role="status">Reading your plan…</p>
      ) : (
        <Rounds
          rows={rows}
          rounds={rounds}
          players={board.players}
          list={list}
          spot={setup.slot}
          onChange={(next) => void plan.change(withRound(rounds, next), setup.slot)}
        />
      )}
    </>
  );
}

function Rounds(props: {
  readonly rows: readonly PlanRow[];
  readonly rounds: readonly PlanRound[];
  readonly players: readonly BoardPlayer[];
  readonly list: readonly BoardPlayer[];
  readonly spot: number;
  readonly onChange: (round: PlanRound) => void;
}): JSX.Element {
  const { rows, rounds, players, list } = props;
  const taken = allPlanned(rounds);
  return (
    <>
      <p class="otbp-sum">{summary(rows, rounds)}</p>
      <ol class="otbp-rounds">
        {rows.map((row) => {
          const pick = props.spot === 0 ? undefined : row.picks?.[0];
          const likely = pick === undefined ? [] : likelyFor(players, list, pick, taken);
          return <Round key={row.round} {...props} row={row} likely={likely} />;
        })}
      </ol>
    </>
  );
}
