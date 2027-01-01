/**
 * A preparation for each league (#2713). `ontheclock.setup.v1` stays the one every page
 * reads: the league in use. Beside it, this keeps what each league had when it was last the
 * one, so going to another league and back loses nothing. A league's keeper choices come
 * along. At most eight are kept; the one used longest ago goes.
 */
import type { TextStore } from "../dashboard/remembered";

export const SETUPS_KEY = "ontheclock.setups.v1";
/** keepers/load.ts's key: a league's keeper choices, one record for whichever is in use. */
const EXTRAS_KEY = "ontheclock.keepers.extras.v1";
export const MAX_SETUPS = 8;

export interface Kept {
  /** "typed", or the site and the league's number. */
  readonly key: string;
  /** Larger: used later. */
  readonly used: number;
  readonly setup: Readonly<Record<string, unknown>>;
  readonly extras?: string;
}

interface Box {
  /** The person chose their own typed rules over their leagues. */
  readonly typed: boolean;
  readonly list: readonly Kept[];
}

export function setupKey(source: unknown): string {
  const { kind, id } = (source ?? {}) as { kind?: unknown; id?: unknown };
  return (kind === "sleeper" || kind === "espn" || kind === "yahoo") && typeof id === "string"
    ? `${kind} ${id}`
    : "typed";
}

const isKept = (one: unknown): one is Kept => {
  const v = one as Partial<Kept> | null;
  return typeof v?.key === "string" && typeof v.used === "number" && typeof v.setup === "object";
};

function read(store: TextStore): Box {
  try {
    const raw = JSON.parse(store.getItem(SETUPS_KEY) ?? "null") as Partial<Box> | null;
    const list = Array.isArray(raw?.list) ? raw.list.filter(isKept) : [];
    return { typed: raw?.typed === true, list };
  } catch {
    return { typed: false, list: [] };
  }
}

function write(store: TextStore, box: Box): void {
  const list = [...box.list].sort((a, b) => b.used - a.used).slice(0, MAX_SETUPS);
  store.setItem(SETUPS_KEY, JSON.stringify({ ...box, list }));
}

export const keptSetups = (store: TextStore): readonly Kept[] => read(store).list;

export const keptSetup = (store: TextStore, key: string): Kept | undefined =>
  read(store).list.find((one) => one.key === key);

export const typedChosen = (store: TextStore): boolean => read(store).typed;

/** The person picked (or left) their typed rules. Never throws. */
export function chooseTyped(store: TextStore, typed: boolean): void {
  try {
    write(store, { ...read(store), typed });
  } catch {
    // Blocked or full storage: the choice lasts for this page.
  }
}

type List = Map<string, Kept>;

/** Puts away what the league left behind had, and brings out the keeper choices of the one
 * gone to. */
function swap(store: TextStore, list: List, from: Kept, to: string): void {
  list.set(from.key, from);
  const theirs = list.get(to)?.extras;
  if (from.extras !== undefined || theirs !== undefined) {
    store.setItem(EXTRAS_KEY, theirs ?? "{}");
  }
}

const withExtras = (extras: string | null | undefined): { extras?: string } =>
  extras === null || extras === undefined ? {} : { extras };

/** Called as the setup in use is saved: `before` is what it replaces, `next` what it
 * becomes. Keeps both, and swaps the keeper choices when the league changes. Never throws:
 * the save itself must not depend on this. */
export function keepSetups(
  store: TextStore,
  before: Readonly<Record<string, unknown>> | null,
  next: { readonly source: unknown },
): void {
  try {
    const box = read(store);
    const to = setupKey(next.source);
    const list: List = new Map(box.list.map((one) => [one.key, one]));
    const extras = store.getItem(EXTRAS_KEY);
    let used = Math.max(Date.now(), ...box.list.map((one) => one.used + 1));
    const from = before === null ? to : setupKey(before.source);
    if (before !== null && from !== to) {
      swap(store, list, { key: from, used, setup: before, ...withExtras(extras) }, to);
      used += 1;
    }
    const setup = next as unknown as Record<string, unknown>;
    const mine = from === to ? extras : list.get(to)?.extras;
    list.set(to, { key: to, used, setup, ...withExtras(mine) });
    write(store, { typed: to === "typed" && box.typed, list: [...list.values()] });
  } catch {
    // Blocked or full storage: only the league in use is kept.
  }
}
