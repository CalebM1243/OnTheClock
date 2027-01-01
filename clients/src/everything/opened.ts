/** The pages opened lately on this device, newest first: addresses only. */
import type { TextStore } from "../dashboard/remembered";

export const OPENED_KEY = "ontheclock.opened.v1";
const KEPT = 6;

export function opened(storage: TextStore): readonly string[] {
  try {
    const list: unknown = JSON.parse(storage.getItem(OPENED_KEY) ?? "[]");
    return Array.isArray(list) ? list.filter((a): a is string => typeof a === "string") : [];
  } catch {
    return [];
  }
}

export function noteOpened(storage: TextStore, address: string): void {
  const next = [address, ...opened(storage).filter((a) => a !== address)].slice(0, KEPT);
  try {
    storage.setItem(OPENED_KEY, JSON.stringify(next));
  } catch {
    // A full or closed store: the row is only a convenience.
  }
}
