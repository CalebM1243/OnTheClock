/** An auction's plan from the account, taking over once the one this browser kept (#3002). */
import { useEffect, useRef } from "preact/hooks";

import { forgetPlan, loadPlan } from "../../cheatsheet/saved-plan";
import type { TextStore } from "../../dashboard/remembered";
import type { PlanServer } from "./load";
import { usePlan, type MoneyPlan, type Plan } from "./use-plan";

export interface MoneyState {
  readonly saved: MoneyPlan | null;
  /** Read from the account: until then nothing may be changed. */
  readonly ready: boolean;
  readonly said: string;
  readonly save: (plan: MoneyPlan) => Promise<boolean>;
}

/** What the cheat sheet called the league when it kept its plan in the browser. */
export const phoneKey = (league: string): string => (league === "none" ? "typed" : league);

export function useMoney(
  server: PlanServer,
  league: string,
  storage: TextStore | undefined,
): MoneyState {
  return useTaken(usePlan(server, league), league, storage, phoneKey(league));
}

/** The auction's part of a plan that is read already. `key`: where this browser kept one
 * before; without it nothing is taken over. */
export function useTaken(
  plan: Plan,
  league: string,
  storage: TextStore | undefined,
  key: string | undefined,
): MoneyState {
  const ready = plan.rounds !== null;
  const taken = useRef("");
  useEffect(() => {
    if (key === undefined || !ready || taken.current === key) return;
    taken.current = key;
    const kept = loadPlan(storage, key);
    if (kept === null) return;
    const spots = Object.entries(kept.dollars)
      .filter(([id]) => /^[A-Z_]+[1-9]\d?$/.test(id))
      .map(([id, dollars]) => ({ id, dollars: Math.max(0, Math.round(dollars)), players: [] }));
    const money = Math.round(kept.money);
    if (plan.money !== null || spots.length === 0 || money < 1)
      return void forgetPlan(storage, key);
    void plan.changeMoney({ money, spots }).then((saved) => {
      if (saved) forgetPlan(storage, key);
    });
  }, [ready, league, key]);
  return { saved: plan.money, ready, said: plan.said, save: plan.changeMoney };
}
