/** The names starred on this device. */
import type { TextStore } from "../dashboard/remembered";

export const KEPT_KEY = "ontheclock.teamnames.v1";
export const MOST_KEPT = 100;
const LONGEST = 60;

export function loadKept(store: Pick<TextStore, "getItem">): string[] {
  try {
    const raw: unknown = JSON.parse(store.getItem(KEPT_KEY) ?? "[]");
    if (!Array.isArray(raw)) return [];
    const names = raw.filter((n): n is string => typeof n === "string" && n.length <= LONGEST);
    return [...new Set(names)].slice(0, MOST_KEPT);
  } catch {
    return []; // blocked or broken storage
  }
}

export function toggleKept(store: TextStore, name: string): string[] {
  const now = loadKept(store);
  const next = now.includes(name)
    ? now.filter((n) => n !== name)
    : [name, ...now].slice(0, MOST_KEPT);
  try {
    store.setItem(KEPT_KEY, JSON.stringify(next));
  } catch {
    // Full or blocked: the star lasts until the page is closed.
  }
  return next;
}
