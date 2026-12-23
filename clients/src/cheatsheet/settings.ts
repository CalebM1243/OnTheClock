/**
 * The league settings form of the cheat sheet: ESPN's defaults, and what this browser
 * remembers of the last settings used (checked on the way in: local storage holds
 * whatever was put there).
 */
import type { RosterSlot, SheetSettings } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";

export const SETTINGS_KEY = "ontheclock.cheatsheet.v1";

/** The slots a league may set on the sheet, in the order the form shows them. */
export const SHEET_SLOTS: readonly (readonly [RosterSlot, string])[] = [
  ["QB", "QB"],
  ["RB", "RB"],
  ["WR", "WR"],
  ["TE", "TE"],
  ["FLEX", "Flex (RB/WR/TE)"],
  ["WRRB_FLEX", "RB/WR flex"],
  ["REC_FLEX", "WR/TE flex"],
  ["SUPER_FLEX", "Superflex (OP)"],
  ["K", "K"],
  ["DEF", "D/ST"],
  ["BN", "Bench spots"],
];

export type Slots = Readonly<Partial<Record<RosterSlot, number>>>;

/** ESPN's default lineup. */
export const ESPN_SLOTS: Slots = { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, K: 1, DEF: 1, BN: 7 };
export const MAX_STARTERS = 20;
const MAX_PER_STARTING_SLOT = 10;
const MAX_BENCH = 30;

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
  slots: ESPN_SLOTS,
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

/** A lineup as the server takes it: known slots, whole counts in range, 1 to 20
 * starters. Anything else gives ESPN's default lineup. */
export function cleanSlots(raw: unknown): Slots {
  if (typeof raw !== "object" || raw === null) return ESPN_SLOTS;
  const value = raw as Record<string, unknown>;
  const slots: Partial<Record<RosterSlot, number>> = {};
  for (const [slot] of SHEET_SLOTS) {
    const top = slot === "BN" ? MAX_BENCH : MAX_PER_STARTING_SLOT;
    const n = whole(value[slot], [0, top], 0);
    if (n > 0) slots[slot] = n;
  }
  const starters = startersIn(slots);
  return starters >= 1 && starters <= MAX_STARTERS ? slots : ESPN_SLOTS;
}

export function startersIn(slots: Slots): number {
  return Object.entries(slots).reduce((sum, [slot, n]) => sum + (slot === "BN" ? 0 : (n ?? 0)), 0);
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
    slots: cleanSlots(value.slots),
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

/** The league's size and lineup from an ESPN league the extension read, over `settings`
 * (scoring isn't kept: it stays as chosen). */
export function fromEspnLeague(
  settings: SheetSettings,
  league: { readonly teams: number | null; readonly slots: Slots },
): SheetSettings {
  return cleanSettings({
    ...settings,
    platform: "espn",
    teams: league.teams ?? settings.teams,
    slots: Object.keys(league.slots).length > 0 ? league.slots : settings.slots,
  });
}
