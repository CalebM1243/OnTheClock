/**
 * The league settings form of the cheat sheet: ESPN's defaults, and what this browser
 * remembers of the last settings used (checked on the way in: local storage holds
 * whatever was put there).
 */
import type { SheetSettings } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";

export const SETTINGS_KEY = "ontheclock.cheatsheet.v1";

/** ESPN's default league: 10 teams, one QB, PPR, a flex, K and D/ST, seven on the bench. */
export const ESPN_DEFAULTS: SheetSettings = {
  platform: "espn",
  teams: 10,
  lineup: "1qb",
  scoring: "ppr",
  bench: 7,
  flex: 1,
  kicker: true,
  tePremium: 0,
  auction: false,
  slot: 1,
};

const LIMITS = {
  teams: [2, 16],
  bench: [0, 30],
  flex: [0, 3],
  slot: [1, 16],
} as const;

function whole(value: unknown, [low, high]: readonly [number, number], fallback: number): number {
  return typeof value === "number" && Number.isInteger(value) && value >= low && value <= high
    ? value
    : fallback;
}

function oneOf<T extends string>(value: unknown, allowed: readonly T[], fallback: T): T {
  return allowed.includes(value as T) ? (value as T) : fallback;
}

/** Settings as the server takes them: every field in range, the slot one of the teams. */
export function cleanSettings(raw: unknown): SheetSettings {
  const value = (typeof raw === "object" && raw !== null ? raw : {}) as Record<string, unknown>;
  const d = ESPN_DEFAULTS;
  const teams = whole(value.teams, LIMITS.teams, d.teams);
  const tep = value.tePremium;
  return {
    platform: oneOf(value.platform, ["espn", "sleeper"], d.platform),
    teams,
    lineup: oneOf(value.lineup, ["1qb", "sf", "2qb"], d.lineup),
    scoring: oneOf(value.scoring, ["ppr", "half", "std"], d.scoring),
    bench: whole(value.bench, LIMITS.bench, d.bench),
    flex: whole(value.flex, LIMITS.flex, d.flex),
    kicker: typeof value.kicker === "boolean" ? value.kicker : d.kicker,
    tePremium: typeof tep === "number" && tep >= 0 && tep <= 2 ? tep : d.tePremium,
    auction: typeof value.auction === "boolean" ? value.auction : d.auction,
    slot: Math.min(whole(value.slot, LIMITS.slot, d.slot), teams),
  };
}

export function loadSettings(store: TextStore): SheetSettings {
  try {
    return cleanSettings(JSON.parse(store.getItem(SETTINGS_KEY) ?? "null"));
  } catch {
    return ESPN_DEFAULTS;
  }
}

export function saveSettings(store: TextStore, settings: SheetSettings): void {
  try {
    store.setItem(SETTINGS_KEY, JSON.stringify(cleanSettings(settings)));
  } catch {
    // Private browsing or a full store: the form just starts from the defaults.
  }
}
