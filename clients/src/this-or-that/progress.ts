/** A half-done round, kept on this device until it is saved or left. */
import type { TextStore } from "../dashboard/remembered";
import type { Answer } from "./model";
import { PROGRESS_KEY } from "./key";

export { PROGRESS_KEY };

export interface Progress {
  /** Null: everybody. */
  readonly position: string | null;
  readonly start: readonly string[];
  readonly answers: readonly Answer[];
}

const ANSWERS: readonly unknown[] = ["keep", "up", "skip"];

function looksRight(value: unknown): value is Progress {
  const p = value as Partial<Progress> | null;
  return (
    !!p &&
    (p.position === null || typeof p.position === "string") &&
    Array.isArray(p.start) &&
    p.start.every((id) => typeof id === "string") &&
    Array.isArray(p.answers) &&
    p.answers.every((a) => ANSWERS.includes(a))
  );
}

export function readProgress(storage: TextStore): Progress | null {
  try {
    const value: unknown = JSON.parse(storage.getItem(PROGRESS_KEY) ?? "null");
    return looksRight(value) ? value : null;
  } catch {
    return null;
  }
}

export function keepProgress(storage: TextStore, progress: Progress | null): void {
  try {
    storage.setItem(PROGRESS_KEY, JSON.stringify(progress));
  } catch {
    // A full or blocked store: the round lasts as long as the page does.
  }
}
