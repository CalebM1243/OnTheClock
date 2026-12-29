/** The choices made on a page's lists, so that a reload finds them (issue #2984): a position, a
 * sort, a filter. Kept for this tab alone, so a new visit starts fresh. A value that makes no
 * sense, or storage that is blocked or full, gives the page's ordinary start. A page whose
 * choices are worth sending to someone keeps them in the address instead. */
import { useState } from "preact/hooks";

import { browserStore } from "./browser-store";
import { CHOICES_KEY, lastForgotten } from "./saved-league";

/** What a kept value must be: the value itself when it makes sense, else `undefined`. */
export type Check<T> = (value: unknown) => T | undefined;

/** One of these, and nothing else. */
export function oneOf<T>(...allowed: readonly T[]): Check<T> {
  return (value) => allowed.find((one) => one === value);
}

export const yesNo: Check<boolean> = oneOf(true, false);

/** A whole number from 0 up to `most`. */
export function upTo(most: number): Check<number> {
  return (value) =>
    typeof value === "number" && Number.isInteger(value) && value >= 0 && value <= most
      ? value
      : undefined;
}

/** A short text, such as a search or a club's letters. */
export const shortText: Check<string> = (value) =>
  typeof value === "string" && value.length <= 80 ? value : undefined;

export function record(value: unknown): Readonly<Record<string, unknown>> | undefined {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : undefined;
}

/** Which forgetting of this browser the choices were made after: signing out in another tab
 * leaves this tab's storage, so what it holds from before is not read. */
function now(): string {
  return lastForgotten(browserStore());
}

function all(): Readonly<Record<string, unknown>> {
  try {
    const kept = record(JSON.parse(sessionStorage.getItem(CHOICES_KEY) ?? "null") as unknown);
    return kept?.at === now() ? (record(kept.chosen) ?? {}) : {};
  } catch {
    return {}; // blocked, or damaged
  }
}

export function keptChoice<T>(name: string, check: Check<T>, ordinary: T): T {
  const chosen = all();
  if (!Object.hasOwn(chosen, name)) return ordinary;
  const found = check(chosen[name]);
  return found === undefined ? ordinary : found;
}

export function keepChoice(name: string, value: unknown): void {
  try {
    const kept = { at: now(), chosen: { ...all(), [name]: value } };
    sessionStorage.setItem(CHOICES_KEY, JSON.stringify(kept));
  } catch {
    // Blocked or full storage: the choice lasts until the page is left.
  }
}

/** `useState` that a reload doesn't lose. */
export function useKept<T>(
  name: string,
  check: Check<T>,
  ordinary: T,
): readonly [T, (next: T | ((was: T) => T)) => void] {
  const [value, setValue] = useState<T>(() => keptChoice(name, check, ordinary));
  const set = (next: T | ((was: T) => T)): void =>
    setValue((was) => {
      const is = typeof next === "function" ? (next as (was: T) => T)(was) : next;
      keepChoice(name, is);
      return is;
    });
  return [value, set];
}

/** Writes these into the address in place, adding nothing to the history, so Back never steps
 * through choices. `null` takes one out. */
export function inAddress(changes: Readonly<Record<string, string | null>>): void {
  const { pathname, search, hash } = location;
  const query = new URLSearchParams(search);
  for (const [name, value] of Object.entries(changes)) {
    if (value === null) query.delete(name);
    else query.set(name, value);
  }
  const words = query.toString().replace(/%2C/g, ",");
  const next = words === "" ? "" : `?${words}`;
  if (next !== search) history.replaceState(history.state, "", `${pathname}${next}${hash}`);
}
