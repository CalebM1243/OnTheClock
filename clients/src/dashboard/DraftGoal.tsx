/** The draft goal from last season, beside the Draft page's list in August (#3049). */
import type { JSX } from "preact";

import { useGoals } from "../league/use-goals";

export function DraftGoal(props: {
  readonly league: string;
  readonly token: string;
  readonly now: number;
}): JSX.Element | null {
  const today = new Date(props.now);
  const august = today.getMonth() === 7;
  const kept = useGoals(
    { fetch: (url, init) => fetch(url, init), serverUrl: location.origin, token: props.token },
    august ? props.league : null,
  );
  const goal = kept.body?.goals.find((g) => g.id === "drafted");
  if (goal === undefined || (kept.body?.season ?? 0) >= today.getFullYear()) return null;
  return (
    <p class="otd-goal">
      Goal: {goal.text}.{" "}
      <button type="button" class="ot-btn" onClick={() => kept.remove(goal)}>
        Drop it
      </button>
    </p>
  );
}
