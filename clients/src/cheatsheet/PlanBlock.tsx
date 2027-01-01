/** My plan on the cheat sheet and its print (#2712, #2774): a line a round, each choice
 * with a box to tick and a name that opens, as My list has them. */
import { createContext, type ComponentChildren, type JSX } from "preact";
import { useContext } from "preact/hooks";

import type { DraftContext, PlanPlayer, PlanRound } from "../core/api.gen";
import type { PlanServer } from "../board/plan/load";
import { leagueKey, planRows, type PlanRow } from "../board/plan/model";
import { useOwnPicks } from "../board/plan/use-own-picks";
import { usePlan } from "../board/plan/use-plan";
import { phoneKey, useTaken, type MoneyState } from "../board/plan/use-money";
import { bareId } from "../core/player-id";
import type { TextStore } from "../dashboard/remembered";
import type { LeagueSetup } from "../site/league-setup";
import type { Row } from "./sheet";
import { SheetName } from "./SheetName";
import { useBoardNames, type LoadNames } from "./use-board-names";

const PlanContext = createContext<{
  readonly rounds: readonly PlanRound[];
  readonly rows: readonly PlanRow[];
  /** The auction's part; `null` where there is no account to read it from. */
  readonly money: MoneyState | null;
}>({ rounds: [], rows: [], money: null });

/** The money plan of the account, for "Your money". */
export const useSheetMoney = (): MoneyState | null => useContext(PlanContext).money;

export function SheetPlan(props: {
  /** The sheet's own server and storage. */
  readonly at: Omit<PlanServer, "token"> & { readonly storage: TextStore };
  readonly token: string;
  readonly setup: LeagueSetup;
  /** An auction's sheet made from a draft link: whose plan it is, and where this browser
   * kept one for that draft. */
  readonly draft?: { readonly league: string; readonly kept: string } | undefined;
  readonly children: ComponentChildren;
}): JSX.Element {
  const { setup, draft } = props;
  const { serverUrl, fetch, storage } = props.at;
  const server = { serverUrl, fetch, token: props.token };
  const league = draft?.league ?? leagueKey(setup.source);
  const plan = usePlan(server, league);
  const kept = draft?.kept ?? (setup.auction ? phoneKey(league) : undefined);
  const money = useTaken(plan, league, storage, kept);
  const own = useOwnPicks(setup, server, storage);
  const value = { rounds: plan.rounds ?? [], rows: planRows(setup, own), money };
  return <PlanContext.Provider value={value}>{props.children}</PlanContext.Provider>;
}

const pickWords = (picks: readonly number[] | null): string => {
  if (picks === null) return "";
  if (picks.length === 0) return " · no pick";
  return ` · pick${picks.length === 1 ? "" : "s"} ${picks.join(" and ")}`;
};

export function PlanBlock(props: {
  /** The sheet's own players, for byes. */
  readonly players: readonly Row[];
  readonly at: Pick<DraftContext, "season" | "settings">;
  readonly loadNames: LoadNames | undefined;
}): JSX.Element | null {
  const plan = useContext(PlanContext);
  const { season, settings } = props.at;
  // An auction has no rounds: its plan is "Your money".
  const auction = settings.draftType === "auction";
  const rounds = auction ? [] : plan.rounds.filter((r) => (r.players ?? []).length > 0);
  const byes = new Map(props.players.map((r) => [bareId(r.id), r.bye]));
  const planned = rounds.flatMap((r) => r.players ?? []);
  const missing = planned.some((p) => !byes.has(bareId(p.playerId)));
  for (const p of useBoardNames(missing, season, props.loadNames)) {
    if (!byes.has(bareId(p.playerId))) byes.set(bareId(p.playerId), p.bye ?? undefined);
  }
  if (rounds.length === 0) return null;
  return (
    <section class="cs-mine cs-plan">
      <h3>My plan</h3>
      <ol>
        {rounds.map((round) => (
          <li key={round.round}>
            <span class="cs-plan-round">
              R{round.round}
              {pickWords(plan.rows.find((row) => row.round === round.round)?.picks ?? null)}
            </span>
            {(round.players ?? []).map((player) => (
              <Choice
                key={player.playerId}
                player={player}
                bye={byes.get(bareId(player.playerId))}
              />
            ))}
            {round.note ? <span class="cs-mine-note">{round.note}</span> : null}
          </li>
        ))}
      </ol>
    </section>
  );
}

function Choice({
  player,
  bye,
}: {
  readonly player: PlanPlayer;
  readonly bye: number | undefined;
}): JSX.Element {
  return (
    <span class="cs-plan-choice">
      <span class="cs-tick" aria-hidden="true" />
      <strong>
        <SheetName
          id={player.playerId}
          name={player.name}
          position={player.position}
          team={player.team}
        />
      </strong>
      <small>{[player.position ?? "–", player.team ?? "–", `bye ${bye ?? "–"}`].join(" · ")}</small>
    </span>
  );
}
