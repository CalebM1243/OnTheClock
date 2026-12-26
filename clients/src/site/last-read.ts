/**
 * What the last read of a Sleeper or Yahoo league gave, so a later read can keep it up to
 * date (a draft order set since, above all) without writing over what the person typed: a
 * field is updated only while it still holds what the read before gave (#1508).
 */
import type { TextStore } from "../dashboard/remembered";
import { cleanSetup, DEFAULT_SETUP, saveSetup, type LeagueSetup } from "./league-setup";

export const LAST_READ_KEY = "ontheclock.read.v1";
/** A read older than this is made again when a prep page opens. */
export const STALE_MS = 24 * 60 * 60 * 1000;
/** While the draft has no order, a prep page asks again after this long. */
export const NO_ORDER_MS = 5 * 60 * 1000;
const MAX_KEPT = 10;

const FIELDS = [
  "teams",
  "scoring",
  "tePremium",
  "passTd",
  "slots",
  "auction",
  "linear",
  "budget",
  "slot",
] as const;
type Field = (typeof FIELDS)[number];

interface LastRead {
  readonly at: number;
  readonly drafted: boolean;
  readonly gave: Readonly<Record<string, unknown>>;
}

/** The league's key here, or null for one this can't keep up to date. */
export function readKey(source: LeagueSetup["source"]): string | null {
  return source.kind === "sleeper" || source.kind === "yahoo"
    ? `${source.kind}:${source.id}`
    : null;
}

function all(store: TextStore): Record<string, LastRead> {
  try {
    const raw: unknown = JSON.parse(store.getItem(LAST_READ_KEY) ?? "null");
    return typeof raw === "object" && raw !== null ? (raw as Record<string, LastRead>) : {};
  } catch {
    return {};
  }
}

function lastRead(store: TextStore, key: string): LastRead | null {
  const found: unknown = all(store)[key];
  const v = (typeof found === "object" && found !== null ? found : {}) as Partial<LastRead>;
  return typeof v.at === "number" && typeof v.gave === "object" && v.gave !== null
    ? { at: v.at, drafted: v.drafted === true, gave: v.gave }
    : null;
}

/** Keep what a read of the league gave. */
export function rememberRead(
  store: TextStore,
  patch: Partial<LeagueSetup>,
  drafted: boolean,
  now = Date.now(),
): void {
  const key = patch.source === undefined ? null : readKey(patch.source);
  if (key === null) return;
  const made = cleanSetup(patch, DEFAULT_SETUP);
  const gave = Object.fromEntries(FIELDS.map((f) => [f, made[f] ?? false]));
  write(store, key, { at: now, drafted, gave });
}

function write(store: TextStore, key: string, read: LastRead): void {
  const others = Object.entries(all(store)).filter(([k]) => k !== key);
  const kept = [[key, read] as const, ...others].slice(0, MAX_KEPT);
  try {
    store.setItem(LAST_READ_KEY, JSON.stringify(Object.fromEntries(kept)));
  } catch {
    // Private browsing or a full store: the next opening reads again.
  }
}

/** Whether a prep page opening now should read the saved league again: its last read is
 * more than a day old, or was made some minutes ago, before the draft order was set. Never
 * after the draft.
 * `facts`: what a read of the league said of its draft, when one was ever made. */
export function wantsRead(
  store: TextStore,
  setup: LeagueSetup,
  facts: { readonly drafted: boolean } | undefined,
  now = Date.now(),
): boolean {
  const key = readKey(setup.source);
  if (key === null || !setup.settingsRead || facts?.drafted === true) return false;
  const last = lastRead(store, key);
  // Read before reads were kept: once, for what was not read then (a rookie draft's picks).
  if (last === null) return facts !== undefined;
  if (last.drafted) return false;
  const noOrder = last.gave.auction !== true && last.gave.slot === 0;
  return now - last.at > (noOrder ? NO_ORDER_MS : STALE_MS);
}

/** Every slot in one order, so two lineups compare by what they hold. */
export function words(value: unknown): string {
  if (typeof value !== "object" || value === null) return JSON.stringify(value ?? false);
  return JSON.stringify(
    Object.entries(value)
      .filter(([, n]) => n !== 0)
      .sort(([a], [b]) => (a < b ? -1 : 1)),
  );
}

/** The part of a new read to take over: the fields nobody changed since the read before,
 * and that now say something else. With no read before, only a spot that wasn't known. */
export function newsOf(
  store: TextStore,
  setup: LeagueSetup,
  patch: Partial<LeagueSetup>,
): Partial<LeagueSetup> {
  const key = readKey(setup.source);
  if (key === null) return {};
  const last = lastRead(store, key);
  const made = cleanSetup(patch, setup);
  const takes = (f: Field): boolean => {
    if (patch[f] === undefined || words(setup[f]) === words(made[f])) return false;
    // A spot nobody knows yet can't be one that was typed.
    if (f === "slot" && setup.slot === 0) return true;
    return last !== null && f in last.gave && words(setup[f]) === words(last.gave[f]);
  };
  return Object.fromEntries(FIELDS.filter(takes).map((f) => [f, made[f]]));
}

/** A page other than a prep page learned the saved league's draft spot (#1637): kept unless
 * the person typed one. `setup` is "Your league" as saved; gives it back as it now is. */
export function learnSpot(
  store: TextStore,
  setup: LeagueSetup,
  patch: Partial<LeagueSetup>,
): LeagueSetup {
  const spot = newsOf(store, setup, patch).slot;
  const key = readKey(setup.source);
  if (spot === undefined || key === null) return setup;
  const next = { ...setup, slot: spot };
  saveSetup(store, next);
  // Only the spot is this read's: what else the read before gave stays as it was.
  const last = lastRead(store, key);
  const made = { at: 0, drafted: false, ...last, gave: { ...last?.gave, slot: spot } };
  write(store, key, made);
  return next;
}
