/**
 * The pages a person pinned (issues #2314, #2536): up to six addresses in this browser, in
 * the order they chose. Per device, never sent anywhere. An address this page doesn't list
 * is kept, so a league that hides a page doesn't forget it.
 */
import { useState } from "preact/hooks";

export const PINS_KEY = "ontheclock.pinned.v1";
export const MAX_PINS = 6;

interface Store {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}

export function pins(store: Pick<Store, "getItem">): readonly string[] {
  try {
    const kept: unknown = JSON.parse(store.getItem(PINS_KEY) ?? "[]");
    if (!Array.isArray(kept)) return [];
    const good = kept.filter((a): a is string => typeof a === "string" && a.startsWith("/app/"));
    return [...new Set(good)].slice(0, MAX_PINS);
  } catch {
    return []; // blocked or unreadable storage
  }
}

/** `list` with `href` pinned or unpinned; `null` when it is full. */
export function toggled(list: readonly string[], href: string): readonly string[] | null {
  if (list.includes(href)) return list.filter((a) => a !== href);
  return list.length >= MAX_PINS ? null : [...list, href];
}

/** `href` swapped with its neighbor among the `shown` ones, so a hidden page never makes a
 * press do nothing. */
export function movedPin(
  list: readonly string[],
  href: string,
  by: -1 | 1,
  shown: readonly string[] = list,
): readonly string[] {
  const other = shown[shown.indexOf(href) + by];
  if (other === undefined || !shown.includes(href)) return list;
  return list.map((a) => (a === href ? other : a === other ? href : a));
}

export interface Pins {
  readonly list: readonly string[];
  /** False when it could not be pinned: six are already. */
  readonly toggle: (href: string) => boolean;
  readonly move: (href: string, by: -1 | 1, shown: readonly string[]) => void;
}

export function usePins(store: Store): Pins {
  const [list, setList] = useState(() => pins(store));
  const save = (next: readonly string[]): void => {
    setList(next);
    try {
      store.setItem(PINS_KEY, JSON.stringify(next));
    } catch {
      // Blocked storage: the pins last until the page closes.
    }
  };
  return {
    list,
    toggle: (href) => {
      const next = toggled(list, href);
      if (next !== null) save(next);
      return next !== null;
    },
    move: (href, by, shown) => save(movedPin(list, href, by, shown)),
  };
}
