/** "You got 6 of your 15 first choices" on the draft record (#2712). */
import type { JSX } from "preact";

import type { BoardFetch } from "../board/load";
import { usePlan } from "../board/plan/use-plan";
import type { DraftRecord } from "./draft-record-store";
import { browserStore } from "../site/browser-store";
import { loadRemembered } from "./remembered";

export function firstsGot(
  record: Pick<DraftRecord, "picks">,
  rounds: readonly { readonly players?: readonly { readonly playerId: string }[] }[],
): { readonly got: number; readonly of: number } {
  const firsts = rounds.flatMap((r) => r.players?.slice(0, 1) ?? []);
  const mine = new Set(record.picks.map((p) => p.id));
  return { got: firsts.filter((p) => mine.has(p.playerId)).length, of: firsts.length };
}

export function PlanFirsts({ record }: { readonly record: DraftRecord }): JSX.Element | null {
  const server = {
    fetch: window.fetch?.bind(window) as unknown as BoardFetch,
    serverUrl: window.location.origin,
    token: loadRemembered(browserStore()).token,
  };
  const plan = usePlan(server, record.league);
  const { got, of } = firstsGot(record, plan.rounds ?? []);
  if (of === 0) return null;
  return (
    <p class="otd-record-note">
      You got {got} of your {of} first {of === 1 ? "choice" : "choices"}.
    </p>
  );
}
