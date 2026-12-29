/**
 * The practice settings a person had chosen when they had to sign in to start: kept in this
 * browser tab (session storage) across the trip to Google and back, then taken away once the
 * draft starts. Only the form's own choices are kept, each checked on the way back in: odd
 * or old data falls back to the usual settings, and a browser that blocks storage loses
 * nothing but this courtesy.
 */
import { DEFAULT_SETTINGS, type PracticeSettings } from "./load";

export const KEPT_KEY = "ontheclock.practice.before-sign-in.v1";

/** What of a browser's storage this needs (session storage, or a stand-in in tests). */
export interface KeptStore {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
}

export interface KeptForm {
  readonly settings: PracticeSettings;
  /** The person enters every pick by hand (no computer teams). */
  readonly byHand: boolean;
  /** The draft spot chosen above Start (0: none); null when it was left as it was. */
  readonly spot: number | null;
}

/** This tab's session storage, or null when the browser blocks it. */
export function tabStore(): KeptStore | null {
  try {
    return typeof sessionStorage === "undefined" ? null : sessionStorage;
  } catch {
    return null; // blocked: reading the property itself throws
  }
}

/** More than any league has: the form checks the spot against the draft's own teams. */
const MOST_TEAMS = 32;
const BUDGETS: readonly number[] = [100, 200, 300, 500, 1000];
const isRecord = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null;
const whole = (v: unknown, from: number, to: number): v is number =>
  typeof v === "number" && Number.isInteger(v) && v >= from && v <= to;
const one = <T extends string>(v: unknown, all: readonly T[]): v is T =>
  typeof v === "string" && (all as readonly string[]).includes(v);

const pickOne = <T extends string>(v: unknown, all: readonly T[], usual: T): T =>
  one(v, all) ? v : usual;
const pickWhole = (v: unknown, from: number, to: number, usual: number): number =>
  whole(v, from, to) ? v : usual;

/** The settings of a record that are valid, the usual ones for the rest. */
function settingsOf(s: Record<string, unknown>): PracticeSettings {
  const d = DEFAULT_SETTINGS;
  const teams = pickWhole(s.teams, 8, 16, d.teams);
  return {
    teams,
    lineup: pickOne(s.lineup, ["1qb", "sf", "2qb"], d.lineup),
    scoring: pickOne(s.scoring, ["ppr", "half", "std"], d.scoring),
    bench: pickWhole(s.bench, 0, 12, d.bench),
    flex: pickWhole(s.flex, 0, 3, d.flex),
    kicker: typeof s.kicker === "boolean" ? s.kicker : d.kicker,
    tePremium: s.tePremium === 0.5 || s.tePremium === 1 ? s.tePremium : d.tePremium,
    slot: s.slot !== null && whole(s.slot, 1, teams) ? s.slot : d.slot,
    draftType: pickOne(s.draftType, ["snake", "auction"], d.draftType),
    budget: BUDGETS.includes(s.budget as number) ? (s.budget as number) : d.budget,
  };
}

/** The form in `raw`, each field checked; null if it isn't a form at all. */
export function readKept(raw: unknown): KeptForm | null {
  if (!isRecord(raw) || !isRecord(raw.settings)) return null;
  const settings = settingsOf(raw.settings);
  const byHand = raw.byHand === true;
  // By hand the spot is a fact about the real room: never a draw.
  return {
    settings: byHand && settings.slot === null ? { ...settings, slot: 1 } : settings,
    byHand,
    spot: whole(raw.spot, 0, MOST_TEAMS) ? raw.spot : null,
  };
}

export function loadKept(store: KeptStore | null): KeptForm | null {
  try {
    const text = store?.getItem(KEPT_KEY) ?? null;
    return text === null ? null : readKept(JSON.parse(text));
  } catch {
    return null;
  }
}

export function saveKept(store: KeptStore | null, form: KeptForm): void {
  try {
    store?.setItem(KEPT_KEY, JSON.stringify(form));
  } catch {
    // Full or blocked: the settings are chosen again, as they were.
  }
}

export function clearKept(store: KeptStore | null): void {
  try {
    store?.removeItem(KEPT_KEY);
  } catch {
    // Nothing to take away if it can't be reached.
  }
}
