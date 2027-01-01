/** What this browser keeps of the draw: the teams as typed, the order last drawn, and how
 * often each set of names was drawn (by a fingerprint of the set, never the names). Nothing
 * of it leaves the browser. */
import type { TextStore } from "../dashboard/remembered";
import { DRAFT_ORDER_KEY } from "../site/saved-league";
import { cleanTeam, MAX_BALLS } from "./draw";

export const PAGE_KEY = DRAFT_ORDER_KEY;
export const COUNTS_KEY = "ontheclock.draft-order.counts.v1";
/** The sets of names whose counts are kept, the newest drawn last. */
const MOST_SETS = 200;

export interface Team {
  readonly name: string;
  readonly balls: number;
}

export interface Drawn {
  /** The labels in the order drawn, first pick first. */
  readonly names: readonly string[];
  /** Their balls, or null when everyone had the same chance. */
  readonly balls: readonly number[] | null;
  readonly at: number;
  readonly count: number;
  /** How many picks have been shown, from the last one up. */
  readonly shown: number;
}

export interface Kept {
  readonly teams: readonly Team[];
  readonly weighted: boolean;
  readonly drawn: Drawn | null;
}

export const BLANK: Team = { name: "", balls: 1 };
export const FRESH: Kept = { teams: [BLANK, BLANK, BLANK, BLANK], weighted: false, drawn: null };

export const ballsOf = (value: unknown): number =>
  typeof value === "number" && Number.isFinite(value)
    ? Math.min(MAX_BALLS, Math.max(0, Math.floor(value)))
    : 1;

function record(value: unknown): Readonly<Record<string, unknown>> {
  return typeof value === "object" && value !== null ? (value as Record<string, unknown>) : {};
}

function read(store: TextStore, key: string): unknown {
  try {
    return JSON.parse(store.getItem(key) ?? "null") as unknown;
  } catch {
    return null;
  }
}

function write(store: TextStore, key: string, value: unknown): void {
  try {
    store.setItem(key, JSON.stringify(value));
  } catch {
    // Blocked or full storage: the page works until it is closed.
  }
}

function drawnOf(value: unknown): Drawn | null {
  const { names, balls, at, count, shown } = record(value);
  if (!Array.isArray(names) || names.length === 0 || typeof at !== "number") return null;
  return {
    names: names.map((n) => cleanTeam(String(n))),
    balls: Array.isArray(balls) ? balls.map(ballsOf) : null,
    at,
    count: typeof count === "number" ? count : 1,
    shown: typeof shown === "number" ? Math.min(Math.max(0, shown), names.length) : 0,
  };
}

export function loadKept(store: TextStore): Kept {
  const { teams, weighted, drawn } = record(read(store, PAGE_KEY));
  if (!Array.isArray(teams)) return FRESH;
  return {
    teams: teams.map((team) => {
      const { name, balls } = record(team);
      return { name: typeof name === "string" ? name : "", balls: ballsOf(balls) };
    }),
    weighted: weighted === true,
    drawn: drawnOf(drawn),
  };
}

export const saveKept = (store: TextStore, kept: Kept): void => write(store, PAGE_KEY, kept);

/** A short fingerprint of a set of names (FNV-1a, twice over), so the counts hold none. */
function fingerprint(names: readonly string[]): string {
  const text = JSON.stringify(names.map((name) => name.toLowerCase()).sort());
  return [0x811c9dc5, 0x050c5d1f]
    .map((seed) => {
      let hash = seed;
      for (let i = 0; i < text.length; i += 1) {
        hash = Math.imul(hash ^ text.charCodeAt(i), 0x01000193);
      }
      return (hash >>> 0).toString(36);
    })
    .join("-");
}

/** One more draw of these names, whatever their order or capitals; says how many that is. */
export function countDraw(store: TextStore, names: readonly string[]): number {
  const key = fingerprint(names);
  const kept = read(store, COUNTS_KEY);
  const sets = Array.isArray(kept) ? (kept as readonly (readonly [string, number])[]) : [];
  const count = (sets.find(([set]) => set === key)?.[1] ?? 0) + 1;
  const others = sets.filter(([set]) => set !== key);
  write(store, COUNTS_KEY, [...others, [key, count]].slice(-MOST_SETS));
  return count;
}
