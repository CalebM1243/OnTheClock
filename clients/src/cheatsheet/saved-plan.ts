/** The auction money plans this browser kept before the account did (#2119). Each is taken
 * over once (board/plan/use-money.ts, #3002); nothing writes a new one. */
import type { TextStore } from "../dashboard/remembered";
import type { Dollars } from "./money-plan";

export const MONEY_PLAN_KEY = "ontheclock.moneyplan.v1";

export interface Saved {
  readonly dollars: Dollars;
  /** What there was to plan with when it was saved. */
  readonly money: number;
}

export function readAll(storage: TextStore | undefined): Record<string, unknown> {
  try {
    const value: unknown = JSON.parse(storage?.getItem(MONEY_PLAN_KEY) || "{}");
    return typeof value === "object" && value !== null ? (value as Record<string, unknown>) : {};
  } catch {
    return {};
  }
}

/** The plan kept for this league, or null when there is none that can be read. */
export function loadPlan(storage: TextStore | undefined, key: string): Saved | null {
  const found = readAll(storage)[key] as Partial<Saved> | null | undefined;
  if (typeof found?.money !== "number" || typeof found.dollars !== "object") return null;
  const dollars = Object.entries(found.dollars ?? {}).filter(
    (e): e is [string, number] => typeof e[1] === "number" && Number.isFinite(e[1]),
  );
  return { money: found.money, dollars: Object.fromEntries(dollars) };
}

/** Drop this league's plan here: the account has it. */
export function forgetPlan(storage: TextStore | undefined, key: string): void {
  try {
    const { [key]: _gone, ...others } = readAll(storage);
    storage?.setItem(MONEY_PLAN_KEY, JSON.stringify(others));
  } catch {
    // It stays, and is passed over: the account's plan comes first.
  }
}
