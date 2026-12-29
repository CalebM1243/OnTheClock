/** Goals for next season: offered and kept under the season card, and shown again where
 * they count. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { Goal, TransactionCard } from "../core/api.gen";
import { benchOf, offeredGoals } from "./goals";
import { loadChoice, loadTransactions } from "./load";
import { useGoals, type Kept } from "./use-goals";
import type { TabProps } from "./types";

const CSS = `
.otl-goals h3 { margin: var(--ot-space-2) 0; }
.otl-goals ul, ul.otl-goals { list-style: none; margin: 0; padding: 0; }
.otl-goals li { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--ot-space-2) var(--ot-space-3); padding: var(--ot-space-2) 0; border-top: 1px solid var(--ot-line); }
.otl-goals li > span:first-child { flex: 1 1 16em; min-width: 0; overflow-wrap: anywhere; }
.otl-goal-actions { display: flex; gap: var(--ot-space-2); }
.otl-goal-line { font-size: var(--ot-text-sm); color: var(--ot-text-2); }
`;

function Buttons(props: { readonly goal: Goal; readonly kept: Kept }): JSX.Element {
  return (
    <span class="otl-goal-actions">
      {["Done", "Drop it"].map((word) => (
        <button
          key={word}
          type="button"
          class="ot-btn"
          onClick={() => props.kept.remove(props.goal)}
        >
          {word}
        </button>
      ))}
    </span>
  );
}

export function GoalList(
  props: TabProps & {
    readonly leagueId: string;
    readonly card: TransactionCard;
    readonly team: number;
  },
): JSX.Element | null {
  const { card, team, platform, leagueId } = props;
  const kept = useGoals(props, `${platform}:${leagueId}`);
  if (kept.body === null) return null;
  const season = card.season ?? null;
  const mine = kept.body.goals;
  const offered = offeredGoals(card, team).filter((o) => !mine.some((g) => g.id === o.id));
  if (mine.length === 0 && offered.length === 0) return null;
  return (
    <div class="otl-goals">
      <style>{CSS}</style>
      <h3>Goals for next season</h3>
      <ul>
        {mine.map((goal) => (
          <li key={goal.id}>
            <span>{goal.text}</span>
            <Buttons goal={goal} kept={kept} />
          </li>
        ))}
        {offered.slice(0, 3 - mine.length).map((goal) => (
          <li key={goal.id}>
            <span>{goal.text}</span>
            <button type="button" class="ot-btn" onClick={() => kept.keep(goal, season)}>
              Keep this goal
            </button>
          </li>
        ))}
      </ul>
      {kept.failed && <p role="alert">We couldn't save that. Try again in a minute.</p>}
    </div>
  );
}

/** The new season's card, read only when there is a goal to measure. */
function useCardNow(props: TabProps & { readonly leagueId: string }, wanted: boolean) {
  const { serverUrl, fetch, token, platform, leagueId, storage } = props;
  const [card, setCard] = useState<TransactionCard | null>(null);
  useEffect(() => {
    setCard(null);
    if (!wanted) return undefined;
    let live = true;
    const username = loadChoice(storage)?.username ?? "";
    void loadTransactions(fetch, serverUrl, token, platform, leagueId, username).then((got) => {
      if (live && got.kind === "ok") setCard(got.card);
    });
    return () => {
      live = false;
    };
  }, [serverUrl, fetch, token, platform, leagueId, wanted]);
  return card;
}

/** How a goal stands this season, in a few words. */
export function standing(goal: Goal, card: TransactionCard): string {
  const mine = card.gap?.find((t) => t.team === card.mine);
  if (mine === undefined) return "";
  const points = (n: number): string => `${Math.round(n)} points`;
  if (goal.id === "lineups") return `${points(benchOf(mine))} on your bench so far.`;
  if (goal.id === "added") return `Pickups have given ${points(mine.could.added ?? 0)} so far.`;
  if (goal.id === "traded") return `Trades have given ${points(mine.could.traded ?? 0)} so far.`;
  return "";
}

/** On This week, from week 1 of the season after the goals were made. */
export function GoalLine(props: TabProps & { readonly leagueId: string }): JSX.Element | null {
  const kept = useGoals(props, `${props.platform}:${props.leagueId}`);
  const made = kept.body?.season ?? null;
  const goals = kept.body?.goals.filter((g) => g.id !== "drafted") ?? [];
  const card = useCardNow(props, made !== null && goals.length > 0);
  if (card === null || made === null || (card.season ?? 0) <= made) return null;
  return (
    <>
      <style>{CSS}</style>
      <ul class="otl-goals otl-goal-line" aria-label="Your goals">
        {goals.map((goal) => (
          <li key={goal.id}>
            <span>{`Goal: ${goal.text}. ${standing(goal, card)}`}</span>
            <Buttons goal={goal} kept={kept} />
          </li>
        ))}
      </ul>
    </>
  );
}
