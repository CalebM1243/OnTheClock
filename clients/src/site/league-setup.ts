/**
 * Your league, told once and used on every draft prep page.
 *
 * One checked record in this browser (`ontheclock.setup.v1`): where it came from, the size,
 * scoring, lineup slot by slot, bench, draft type and the person's draft spot. Whatever
 * local storage holds is checked field by field on the way in (a bad field falls back, the
 * rest is kept). When nothing is saved yet it starts from what the cheat sheet, the keepers
 * page or the prep board saved last (in that order), so nobody sets it up again; those old
 * keys are read, never deleted.
 */
import type { RosterSlot, SheetSettings } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import {
  cleanSettings,
  cleanSlots,
  ESPN_DEFAULTS,
  loadSettings,
  SETTINGS_KEY as CHEAT_SHEET_KEY,
  type Slots,
} from "../cheatsheet/settings";

export const SETUP_KEY = "ontheclock.setup.v1";
const KEEPERS_KEY = "ontheclock.keepers.format.v1";
const BOARD_KEY = "ontheclock.board.format.v1";

export type Source =
  | { readonly kind: "typed" }
  | { readonly kind: "sleeper"; readonly id: string }
  | { readonly kind: "espn"; readonly id: string };

export type Lineup = "1qb" | "sf" | "2qb";
export type Scoring = "ppr" | "half" | "std";

export interface LeagueSetup {
  readonly source: Source;
  /** Whose scoring the cheat sheet uses (its numbers differ a little). */
  readonly platform: "espn" | "sleeper";
  readonly teams: number;
  readonly scoring: Scoring;
  /** False after a league was filled in whose scoring we can't read (ESPN's): the bar
   * says "check this" until the person confirms it. */
  readonly scoringChecked: boolean;
  readonly tePremium: number;
  readonly passTd: 4 | 6;
  readonly auction: boolean;
  readonly budget: number;
  /** The person's first-round spot (1 to teams). */
  readonly slot: number;
  /** The whole lineup and bench, slot by slot: the one truth for the lineup, bench and
   * flex spots below. */
  readonly slots: Slots;
}

export const DEFAULT_SETUP: LeagueSetup = {
  source: { kind: "typed" },
  platform: ESPN_DEFAULTS.platform,
  teams: ESPN_DEFAULTS.teams,
  scoring: ESPN_DEFAULTS.scoring,
  scoringChecked: true,
  tePremium: 0,
  passTd: 4,
  auction: false,
  budget: 200,
  slot: 1,
  slots: cleanSlots(undefined),
};

// ------------------------------------------------------------ what the slots say

export function lineupOf(slots: Slots): Lineup {
  if ((slots.SUPER_FLEX ?? 0) > 0) return "sf";
  return (slots.QB ?? 0) >= 2 ? "2qb" : "1qb";
}

export const flexOf = (slots: Slots): number => slots.FLEX ?? 0;
export const benchOf = (slots: Slots): number => slots.BN ?? 0;
export const hasKicker = (slots: Slots): boolean => (slots.K ?? 0) > 0;

/** `slots` with the quarterback lineup, flex spots or bench changed (a count of 0 takes
 * the slot out). */
export function withSlots(
  slots: Slots,
  change: {
    readonly lineup?: Lineup;
    readonly flex?: number;
    readonly bench?: number;
  },
): Slots {
  const next: Partial<Record<RosterSlot, number>> = { ...slots };
  const put = (slot: RosterSlot, n: number): void => {
    next[slot] = n; // a count of 0 is dropped when the lineup is checked
  };
  if (change.lineup !== undefined) {
    put("QB", change.lineup === "2qb" ? 2 : 1);
    put("SUPER_FLEX", change.lineup === "sf" ? 1 : 0);
  }
  if (change.flex !== undefined) put("FLEX", change.flex);
  if (change.bench !== undefined) put("BN", change.bench);
  return next;
}

// ------------------------------------------------------------------ checking

const whole = (v: unknown, low: number, high: number, fallback: number): number =>
  typeof v === "number" && Number.isInteger(v) && v >= low && v <= high ? v : fallback;

function sourceOf(raw: unknown): Source {
  if (typeof raw === "object" && raw !== null) {
    const v = raw as { kind?: unknown; id?: unknown };
    if ((v.kind === "sleeper" || v.kind === "espn") && typeof v.id === "string") {
      if (/^\d{1,25}$/.test(v.id)) return { kind: v.kind, id: v.id };
    }
  }
  return DEFAULT_SETUP.source;
}

/** The fields that are plain choices, each checked on its own. */
function choices(v: Record<string, unknown>, base: LeagueSetup) {
  const tep = v.tePremium;
  return {
    platform: v.platform === "espn" || v.platform === "sleeper" ? v.platform : base.platform,
    scoring:
      v.scoring === "ppr" || v.scoring === "half" || v.scoring === "std" ? v.scoring : base.scoring,
    scoringChecked: typeof v.scoringChecked === "boolean" ? v.scoringChecked : base.scoringChecked,
    tePremium: typeof tep === "number" && tep >= 0 && tep <= 2 ? tep : base.tePremium,
    passTd: v.passTd === 4 || v.passTd === 6 ? v.passTd : base.passTd,
    auction: typeof v.auction === "boolean" ? v.auction : base.auction,
  };
}

/** A setup from whatever was stored: every field checked on its own, bad ones fall back to
 * `base`. */
export function cleanSetup(raw: unknown, base: LeagueSetup = DEFAULT_SETUP): LeagueSetup {
  const v = (typeof raw === "object" && raw !== null ? raw : {}) as Record<string, unknown>;
  const teams = whole(v.teams, 2, 20, base.teams);
  return {
    ...choices(v, base),
    source: "source" in v ? sourceOf(v.source) : base.source,
    teams,
    budget: whole(v.budget, 1, 1000, base.budget),
    slot: Math.min(whole(v.slot, 1, 20, base.slot), teams),
    slots: "slots" in v ? cleanSlots(v.slots) : base.slots,
  };
}

// ------------------------------------------------------------ the old keys

/** What an older page saved, as a setup (null if it saved nothing usable). */
function fromCheatSheet(store: TextStore): LeagueSetup | null {
  if (store.getItem(CHEAT_SHEET_KEY) === null) return null;
  const s = loadSettings(store);
  return cleanSetup({
    platform: s.platform,
    teams: s.teams,
    scoring: s.scoring,
    tePremium: s.tePremium,
    auction: s.auction,
    slot: s.slot,
    slots: s.slots,
  });
}

function json(store: TextStore, key: string): Record<string, unknown> | null {
  try {
    const raw: unknown = JSON.parse(store.getItem(key) ?? "null");
    return typeof raw === "object" && raw !== null ? (raw as Record<string, unknown>) : null;
  } catch {
    return null;
  }
}

function fromKeepers(store: TextStore): LeagueSetup | null {
  const v = json(store, KEEPERS_KEY);
  if (v === null) return null;
  const lineup: Lineup = v.lineup === "sf" || v.lineup === "2qb" ? v.lineup : "1qb";
  const base = ESPN_DEFAULTS.slots ?? {};
  let slots = withSlots(base, {
    lineup,
    flex: whole(v.flex, 0, 3, 1),
    bench: whole(v.bench, 0, 30, 6),
  });
  if (v.kicker === false) slots = { ...slots, K: 0 };
  return cleanSetup({
    teams: v.teams,
    scoring: v.scoring,
    tePremium: v.tePremium,
    auction: v.draftType === "auction",
    budget: v.budget,
    slot: v.slot,
    slots,
  });
}

function fromBoard(store: TextStore): LeagueSetup | null {
  const v = json(store, BOARD_KEY);
  if (v === null) return null;
  return cleanSetup({
    teams: v.teams,
    scoring: v.scoring,
    passTd: v.passTd,
    slots: withSlots(cleanSlots(undefined), { lineup: v.superflex === true ? "sf" : "1qb" }),
  });
}

/** The setup to use: the saved one, else what an older page saved (the cheat sheet's,
 * then the keepers page's, then the board's), else ESPN's usual league. */
export function loadSetup(store: TextStore): LeagueSetup {
  try {
    const saved = json(store, SETUP_KEY);
    if (saved !== null) return cleanSetup(saved);
  } catch {
    return DEFAULT_SETUP;
  }
  for (const old of [fromCheatSheet, fromKeepers, fromBoard]) {
    try {
      const found = old(store);
      if (found !== null) return found;
    } catch {
      // Storage that can't be read: the next one, then the defaults.
    }
  }
  return DEFAULT_SETUP;
}

export function saveSetup(store: TextStore, setup: LeagueSetup): void {
  try {
    store.setItem(SETUP_KEY, JSON.stringify(cleanSetup(setup)));
  } catch {
    // Private browsing or a full store: this visit keeps it, the next starts again.
  }
}

// ------------------------------------------------------ what each page reads

/** The cheat sheet's settings (the platform and every field it sends). */
export function sheetSettings(setup: LeagueSetup): SheetSettings {
  const slots = setup.slots;
  return cleanSettings({
    platform: setup.platform,
    teams: setup.teams,
    lineup: lineupOf(slots),
    scoring: setup.scoring,
    bench: benchOf(slots),
    flex: flexOf(slots),
    kicker: hasKicker(slots),
    tePremium: setup.tePremium,
    auction: setup.auction,
    slot: setup.slot,
    slots,
  });
}

/** The setup with the cheat sheet's settings put in it. */
export function withSheetSettings(setup: LeagueSetup, s: SheetSettings): LeagueSetup {
  return cleanSetup(
    {
      ...setup,
      platform: s.platform,
      teams: s.teams,
      scoring: s.scoring,
      tePremium: s.tePremium,
      auction: s.auction,
      slot: s.slot,
      slots: s.slots,
    },
    setup,
  );
}

/** The prep board's format. */
export function boardFormat(setup: LeagueSetup): {
  readonly scoring: Scoring;
  readonly superflex: boolean;
  readonly teams: number;
  readonly passTd: 4 | 6;
} {
  return {
    scoring: setup.scoring,
    superflex: lineupOf(setup.slots) !== "1qb",
    teams: setup.teams,
    passTd: setup.passTd,
  };
}

const SCORING_WORDS: Record<Scoring, string> = {
  ppr: "PPR",
  half: "half PPR",
  std: "standard",
};
const LINEUP_WORDS: Record<Lineup, string> = { "1qb": "1 QB", sf: "superflex", "2qb": "2 QB" };

/** "10 teams · PPR · 1 QB · snake": the bar's one line. */
export function describeSetup(setup: LeagueSetup): string {
  const scoring = setup.scoringChecked ? SCORING_WORDS[setup.scoring] : "scoring: check this";
  return [
    `${setup.teams} teams`,
    scoring,
    LINEUP_WORDS[lineupOf(setup.slots)],
    setup.auction ? "auction" : "snake",
  ].join(" · ");
}
