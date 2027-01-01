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
import type { LeagueFormat, RosterSlot, SheetSettings, YahooSetupOut } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import {
  cleanSettings,
  cleanSlots,
  ESPN_DEFAULTS,
  ESPN_SLOTS,
  SETTINGS_KEY as CHEAT_SHEET_KEY,
  type Slots,
  usualStarters,
} from "../cheatsheet/settings";
import { keepSetups } from "./setups";

export const SETUP_KEY = "ontheclock.setup.v1";
const KEEPERS_KEY = "ontheclock.keepers.format.v1";
const BOARD_KEY = "ontheclock.board.format.v1";
const MAX_LEAGUE_NAME = 60;

/** True when this browser has a league saved by any prep page. False is a first visit:
 * the setup is only ESPN's usual league, nothing the person told us. */
export function hasSavedLeague(store: TextStore): boolean {
  try {
    return [SETUP_KEY, CHEAT_SHEET_KEY, KEEPERS_KEY, BOARD_KEY].some(
      (key) => store.getItem(key) !== null,
    );
  } catch {
    return true; // blocked storage: never fill anything in unasked
  }
}

/** The sizes every prep page can use (the board and practice start at 4, the sheet stops at
 * 16). */
export const MIN_TEAMS = 4;
export const MAX_TEAMS = 16;

/** The nearest size the pages take (4 to 16 teams). */
export function fitTeams(teams: number): number {
  return Math.min(MAX_TEAMS, Math.max(MIN_TEAMS, Math.round(teams)));
}

/** A line for a league whose size the pages can't take, or "" when it fits. */
export function sizeNote(teams: number): string {
  return teams >= MIN_TEAMS && teams <= MAX_TEAMS
    ? ""
    : `Your league has ${teams} teams; these pages take ${MIN_TEAMS} to ${MAX_TEAMS}, so ${fitTeams(teams)} is used. `;
}

export type Source =
  | { readonly kind: "typed" }
  | { readonly kind: "sleeper"; readonly id: string; readonly name?: string }
  | { readonly kind: "espn"; readonly id: string; readonly name?: string }
  | { readonly kind: "yahoo"; readonly id: string; readonly name?: string };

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
  /** False after a league was named (on the League page) whose settings were not read:
   * the bar says "settings: check these" until they are filled in or edited. */
  readonly settingsRead: boolean;
  readonly tePremium: number;
  readonly passTd: 4 | 6;
  /** True once the lineup and passing touchdown are the league's (read from Sleeper) or
   * the person's (edited): a Sleeper setup saved before they were read has it false and
   * is read again once. */
  readonly formatRead: boolean;
  readonly auction: boolean;
  /** A draft in the same order every round (known only from a Sleeper read). */
  readonly linear?: boolean;
  readonly budget: number;
  /** The person's first-round spot (1 to teams); 0: not known. */
  readonly slot: number;
  /** The whole lineup and bench, slot by slot: the one truth for the lineup, bench and
   * flex spots below. */
  readonly slots: Slots;
  /** The league's own number of teams, which `teams` is fitted from (#1569). */
  readonly leagueTeams?: number;
  /** "guillotine", "dynasty" and so on; "" or absent: a one-year league or not read. */
  readonly formatName?: string;
  /** A league whose coming Sleeper draft takes rookies only (issue #1578). */
  readonly rookie?: RookieDraft | undefined;
  /** Starting spots for individual defenders (DL, LB, DB, IDP flex) in a filled-in Sleeper
   * league; 0 when none or not read. We don't rate defenders, so the pages say so. */
  readonly defenders: number;
}

export interface RookieDraft {
  /** The Sleeper league it was read from: it says nothing about another one. */
  readonly id: string;
  readonly rounds: number;
  /** The person's picks, by number in the whole draft. */
  readonly picks: readonly number[];
}

/** A saved rookie draft, or `undefined` when it is not one. */
function rookieOf(raw: unknown): RookieDraft | undefined {
  const v = raw as Partial<RookieDraft> | null | undefined;
  return (v?.rounds ?? 0) > 0 && Array.isArray(v?.picks) ? (v as RookieDraft) : undefined;
}

export const DEFAULT_SETUP: LeagueSetup = {
  source: { kind: "typed" },
  platform: ESPN_DEFAULTS.platform,
  teams: ESPN_DEFAULTS.teams,
  scoring: ESPN_DEFAULTS.scoring,
  scoringChecked: true,
  settingsRead: true,
  tePremium: 0,
  passTd: 4,
  formatRead: false,
  auction: false,
  budget: 200,
  slot: 0,
  slots: cleanSlots(undefined),
  defenders: 0,
};

// ------------------------------------------------------------ what the slots say

export function lineupOf(slots: Slots): Lineup {
  if ((slots.SUPER_FLEX ?? 0) > 0) return "sf";
  return (slots.QB ?? 0) >= 2 ? "2qb" : "1qb";
}

export const flexOf = (slots: Slots): number => slots.FLEX ?? 0;
/** Every kind of flex spot together, at most 3 (what the keeper calculator takes). */
export const allFlexOf = (slots: Slots): number =>
  Math.min(3, (slots.FLEX ?? 0) + (slots.WRRB_FLEX ?? 0) + (slots.REC_FLEX ?? 0));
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
    const v = raw as { kind?: unknown; id?: unknown; name?: unknown };
    if (
      (v.kind === "sleeper" || v.kind === "espn" || v.kind === "yahoo") &&
      typeof v.id === "string"
    ) {
      if (/^\d{1,25}$/.test(v.id)) {
        const name = typeof v.name === "string" ? v.name.trim().slice(0, MAX_LEAGUE_NAME) : "";
        return name === "" ? { kind: v.kind, id: v.id } : { kind: v.kind, id: v.id, name };
      }
    }
  }
  return DEFAULT_SETUP.source;
}

/** The yes/no and small-choice fields of `v` that are good, and only those. */
function flagFields(v: Record<string, unknown>): Partial<LeagueSetup> {
  const out: { -readonly [K in keyof LeagueSetup]?: LeagueSetup[K] } = {};
  if (typeof v.scoringChecked === "boolean") out.scoringChecked = v.scoringChecked;
  if (typeof v.settingsRead === "boolean") out.settingsRead = v.settingsRead;
  if (typeof v.formatRead === "boolean") out.formatRead = v.formatRead;
  const tep = v.tePremium;
  if (typeof tep === "number" && tep >= 0 && tep <= 2) out.tePremium = tep;
  if (v.passTd === 4 || v.passTd === 6) out.passTd = v.passTd;
  if (typeof v.auction === "boolean") out.auction = v.auction;
  if (typeof v.linear === "boolean") out.linear = v.linear;
  if (typeof v.formatName === "string" && /^[a-z ]{0,24}$/.test(v.formatName)) {
    out.formatName = v.formatName;
  }
  return out;
}

/** The whole-number fields of `v` that are in range, and only those. */
function wholeFields(v: Record<string, unknown>): Partial<LeagueSetup> {
  const out: { -readonly [K in keyof LeagueSetup]?: LeagueSetup[K] } = {};
  const teams = whole(v.teams, MIN_TEAMS, MAX_TEAMS, 0);
  if (teams > 0) out.teams = teams;
  const budget = whole(v.budget, 1, 1000, 0);
  if (budget > 0) out.budget = budget;
  const slot = whole(v.slot, 0, MAX_TEAMS, -1);
  if (slot >= 0) out.slot = slot;
  const real = whole(v.leagueTeams, 1, 64, 0);
  if (real > 0) out.leagueTeams = real;
  const defenders = whole(v.defenders, 0, 20, -1);
  if (defenders >= 0) out.defenders = defenders;
  return out;
}

/** The fields of `raw` that are good, and only those. */
function validPart(raw: unknown): Partial<LeagueSetup> {
  const v = (typeof raw === "object" && raw !== null ? raw : {}) as Record<string, unknown>;
  const out: { -readonly [K in keyof LeagueSetup]?: LeagueSetup[K] } = {};
  if (v.platform === "espn" || v.platform === "sleeper") out.platform = v.platform;
  if (v.scoring === "ppr" || v.scoring === "half" || v.scoring === "std") out.scoring = v.scoring;
  Object.assign(out, flagFields(v), wholeFields(v));
  if ("source" in v) out.source = sourceOf(v.source);
  if ("rookie" in v) out.rookie = rookieOf(v.rookie);
  // `cleanSlots` answers ESPN's lineup itself for one that is no lineup: not a saved one.
  const slots = cleanSlots(v.slots);
  if ("slots" in v && slots !== ESPN_SLOTS) out.slots = slots;
  return out;
}

type Patch = { -readonly [K in keyof LeagueSetup]?: LeagueSetup[K] };

const leagueOf = (source: Source): string =>
  source.kind === "typed" ? "typed" : `${source.kind} ${source.id}`;

/** The setup with `raw`'s good fields over `base`; the draft spot stays among the teams. */
export function cleanSetup(raw: unknown, base: LeagueSetup = DEFAULT_SETUP): LeagueSetup {
  const part = validPart(raw);
  const merged = { ...base, ...part };
  // Another league's real size and kind say nothing about this one.
  if (part.source !== undefined && leagueOf(part.source) !== leagueOf(base.source)) {
    if (part.leagueTeams === undefined) delete (merged as Patch).leagueTeams;
    if (part.formatName === undefined) delete (merged as Patch).formatName;
  }
  const { rookie, ...rest } = { ...merged, slot: Math.min(merged.slot, merged.teams) };
  const theirs = rest.source.kind === "sleeper" && rest.source.id === rookie?.id;
  return theirs ? { ...rest, rookie } : rest;
}

// ------------------------------------------------------------ the old keys

function json(store: TextStore, key: string): Record<string, unknown> | null {
  try {
    const raw: unknown = JSON.parse(store.getItem(key) ?? "null");
    return typeof raw === "object" && raw !== null ? (raw as Record<string, unknown>) : null;
  } catch {
    return null;
  }
}

/** The good fields an older page saved, as setup fields. The cheat sheet's save has the
 * same names; the keepers page's lineup, flex, bench and kicker are the lineup's slots. */
function fromKeepers(v: Record<string, unknown>): Partial<LeagueSetup> {
  const part = validPart({ ...v, auction: v.draftType === "auction" });
  const lineup = v.lineup === "sf" || v.lineup === "2qb" || v.lineup === "1qb" ? v.lineup : null;
  if (lineup === null && !("flex" in v || "bench" in v || "kicker" in v)) return part;
  let slots = withSlots(cleanSlots(undefined), {
    lineup: lineup ?? "1qb",
    flex: whole(v.flex, 0, 3, 1),
    bench: whole(v.bench, 0, 30, 6),
  });
  if (v.kicker === false) slots = { ...slots, K: 0 };
  return { ...part, slots };
}

function fromBoard(v: Record<string, unknown>): Partial<LeagueSetup> {
  const part = validPart(v);
  if (typeof v.superflex !== "boolean") return part;
  return {
    ...part,
    slots: withSlots(cleanSlots(undefined), { lineup: v.superflex ? "sf" : "1qb" }),
  };
}

/** A Sleeper setup saved before the lineup and passing touchdown were read: the old fill
 * always gave 4 points, 2 RB, 2 WR, 1 TE and no RB/WR or WR/TE flex, so anything else in
 * the save is the person's own and counts as read (it is never read over). */
function withFormatRead(saved: Record<string, unknown>): Record<string, unknown> {
  if ("formatRead" in saved) return saved;
  const source = saved.source as { kind?: unknown } | null | undefined;
  if (source?.kind !== "sleeper") return saved;
  const own = saved.passTd !== undefined && saved.passTd !== 4;
  return own || lineupIsOwn(cleanSlots(saved.slots)) ? { ...saved, formatRead: true } : saved;
}

/** Whether a lineup is not the one the old Sleeper fill gave (2 RB, 2 WR, 1 TE, no RB/WR
 * or WR/TE flex). */
function lineupIsOwn(slots: Slots): boolean {
  if (slots === ESPN_SLOTS) return false;
  const usual = (slots.RB ?? 0) === 2 && (slots.WR ?? 0) === 2 && (slots.TE ?? 0) === 1;
  return !usual || (slots.WRRB_FLEX ?? 0) + (slots.REC_FLEX ?? 0) > 0;
}

/** The setup to use: the saved one, else what the older pages saved, field by field (the
 * cheat sheet's first, then the keepers page's, then the board's: a field one of them
 * lacks or has damaged comes from the next), else ESPN's usual league. */
export function loadSetup(store: TextStore): LeagueSetup {
  const read = (key: string): Record<string, unknown> | null => {
    try {
      return json(store, key);
    } catch {
      return null;
    }
  };
  const saved = read(SETUP_KEY);
  if (saved !== null) return cleanSetup(withFormatRead(saved));
  const sheet = read(CHEAT_SHEET_KEY);
  const keepers = read(KEEPERS_KEY);
  const board = read(BOARD_KEY);
  return cleanSetup({
    ...(board === null ? {} : fromBoard(board)),
    ...(keepers === null ? {} : fromKeepers(keepers)),
    ...(sheet === null ? {} : validPart(sheet)),
  });
}

export function saveSetup(store: TextStore, setup: LeagueSetup): void {
  try {
    const next = cleanSetup(setup);
    keepSetups(store, json(store, SETUP_KEY), next);
    store.setItem(SETUP_KEY, JSON.stringify(next));
  } catch {
    // Private browsing or a full store: this visit keeps it, the next starts again.
  }
}

// ------------------------------------------------------ what each page reads

/** The budget the sheet prices: an auction keeps $1 of it for each defender spot, as the
 * live draft does, since the sheet has no players for them. */
function auctionMoney(setup: LeagueSetup): number {
  if (!setup.auction || setup.rookie !== undefined) return setup.budget;
  const left = setup.budget - setup.defenders;
  return left >= 1 ? left : setup.budget;
}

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
    // 0 (not known) becomes the sheet's usual spot, 1.
    slot: setup.slot,
    slots,
    budget: auctionMoney(setup),
    passTd: setup.passTd,
    pool: setup.rookie === undefined ? "all" : "rookies",
  });
}

/** The prep board's format. */
export function boardFormat(setup: LeagueSetup): {
  readonly scoring: Scoring;
  readonly superflex: boolean;
  readonly teams: number;
  readonly passTd: 4 | 6;
  readonly tePremium?: number;
  readonly slots?: Slots;
} {
  const superflex = lineupOf(setup.slots) !== "1qb";
  const usual = usualStarters(setup.slots, {
    lineup: superflex ? "sf" : "1qb",
    flex: 1,
    kicker: true,
  });
  return {
    scoring: setup.scoring,
    superflex,
    teams: setup.teams,
    passTd: setup.passTd,
    ...(setup.tePremium > 0 ? { tePremium: setup.tePremium } : {}),
    ...(usual ? {} : { slots: setup.slots }),
  };
}

const SCORING_WORDS: Record<Scoring, string> = {
  ppr: "PPR",
  half: "half PPR",
  std: "standard",
};
export const LINEUP_WORDS: Record<Lineup, string> = {
  "1qb": "1 QB",
  sf: "superflex",
  "2qb": "2 QB",
};

export const isScoring = (v: unknown): v is Scoring => v === "ppr" || v === "half" || v === "std";
export const scoringWords = (scoring: Scoring): string => SCORING_WORDS[scoring];

const SITE_NAMES = { sleeper: "Sleeper", espn: "ESPN", yahoo: "Yahoo" } as const;

/** The league by name, never by its number: "Your league" for settings that were typed. */
export function leagueLabel(source: Source): string {
  if (source.kind === "typed") return "Your league";
  return source.name ?? `${SITE_NAMES[source.kind]} league`;
}

/** The settings line for a narrow screen: what every league has (1 QB, a snake draft) is
 * left out; scoring nobody confirmed is said in two words. */
export function describeShort(setup: LeagueSetup): string {
  if (!setup.settingsRead) return "Settings not read yet";
  const skip = [LINEUP_WORDS["1qb"], "snake"];
  return describeSetup(setup)
    .split(" · ")
    .filter((part) => !skip.includes(part))
    .map((part) => (part === UNCHECKED ? "check scoring" : part))
    .join(" · ");
}

const UNCHECKED = "scoring: check this";

/** "10 teams · PPR · 1 QB · snake · pick 5": the bar's one line (a snake draft's spot is
 * left out while it isn't known). */
export function describeSetup(setup: LeagueSetup): string {
  const scoring = !setup.settingsRead
    ? "settings: check these"
    : setup.scoringChecked
      ? SCORING_WORDS[setup.scoring]
      : UNCHECKED;
  const { leagueTeams: real = 0, formatName = "" } = setup;
  return [
    // The league's own size, unless the pages' size was changed since.
    `${fitTeams(real) === setup.teams && real > 0 ? real : setup.teams} teams`,
    ...(formatName === "" ? [] : [formatName]),
    scoring,
    LINEUP_WORDS[lineupOf(setup.slots)],
    setup.auction ? "auction" : setup.linear === true ? "linear" : "snake",
    ...(setup.auction || setup.slot === 0 ? [] : [`pick ${setup.slot}`]),
  ].join(" · ");
}

/** The pages hold a passing touchdown of 4 or 6 points: the nearer one (5 goes to 4, the
 * usual), and the words for a league that pays something else or didn't say. */
export function passTdFrom(
  points: number | null,
  site = "Sleeper",
): { value: 4 | 6; note: string } {
  if (points === null) {
    return {
      value: 4,
      note: `${site} didn't say what a passing touchdown pays: 4 points is used, check it.`,
    };
  }
  const value = points > 5 ? 6 : 4;
  return {
    value,
    note:
      points === 4 || points === 6
        ? ""
        : `Your league pays ${points} for a passing touchdown; these pages take 4 or 6, so ${value} is used.`,
  };
}

/** The lineup a Sleeper league lists (its own spots, bench and flex kinds), or `null` when
 * it lists none the pages can hold (then the usual lineup is used and said so). */
function sleeperSlots(l: LeagueFormat): Slots | null {
  const slots = cleanSlots(l.slots);
  // `cleanSlots` answers ESPN's lineup itself (the same object) for one that is none.
  return slots === ESPN_SLOTS ? null : slots;
}

type LeftOut = LeagueFormat["scoringLeftOut"][number];

/** How a scoring rule the pages don't count reads in a sentence. Catches have their own. */
const LEFT_OUT_WORDS: Record<Exclude<LeftOut, "receptions">, string> = {
  first_downs: "first downs",
  carries: "carries",
  yardage_bonuses: "yardage bonuses",
  quarterback: "quarterback completions, attempts or sacks",
};

/** "a, b and c". */
function listed(words: readonly string[]): string {
  const last = words[words.length - 1] ?? "";
  return words.length < 2 ? last : `${words.slice(0, -1).join(", ")} and ${last}`;
}

/** What the prep pages don't count of a league's scoring, in words; "" for none. */
function leftOutNote(l: LeagueFormat): string {
  // An answer from a server older than this page has no such list.
  const leftOut = (l.scoringLeftOut as LeagueFormat["scoringLeftOut"] | undefined) ?? [];
  if (leftOut.length === 0) return "";
  const used = SCORING_WORDS[l.scoring];
  const paid = l.catchPoints === null ? "some catches differently" : `${l.catchPoints} a catch`;
  const catches = leftOut.includes("receptions")
    ? `Your league pays ${paid}. These pages use ${used} scoring.`
    : "";
  const rest = listed(leftOut.flatMap((c) => (c === "receptions" ? [] : [LEFT_OUT_WORDS[c]])));
  const others =
    rest === ""
      ? ""
      : catches === ""
        ? `Your league also scores ${rest}. These pages count ${used} scoring, so its players will be ranked a little differently.`
        : `It also scores ${rest}, which these pages don't count.`;
  return [catches, others, "Your live draft uses your league's own scoring."]
    .filter((part) => part !== "")
    .join(" ");
}

/** The words after a Sleeper (or Yahoo) fill: what was read, and what had to be changed
 * to fit. */
export function sleeperFillNote(l: LeagueFormat, site = "Sleeper"): string {
  const lineup =
    sleeperSlots(l) === null
      ? "Your lineup is one these pages can't hold, so the usual 2 RB, 2 WR, 1 TE is used: check it."
      : "";
  const budget =
    l.draftType === "auction" && l.leagueBudget !== null
      ? `Your league's auction budget is $${l.leagueBudget}; these pages take up to $1000, so $${l.budget} is used.`
      : "";
  return [
    `Filled in from your ${site} league.`,
    lineup,
    passTdFrom(l.passTd, site).note,
    budget,
    leftOutNote(l),
  ]
    .filter((part) => part !== "")
    .join(" ");
}

/** The setup a Sleeper league read gives (a draft spot it doesn't name stays not known). */
export function setupFromSleeper(
  l: LeagueFormat,
  id: string,
  leagueName?: string | null,
): Partial<LeagueSetup> {
  const name = (leagueName ?? "").trim().slice(0, MAX_LEAGUE_NAME);
  return {
    source: name === "" ? { kind: "sleeper", id } : { kind: "sleeper", id, name },
    platform: "sleeper",
    teams: fitTeams(l.teams),
    leagueTeams: l.leagueTeams ?? l.teams,
    formatName: l.formatName,
    scoring: l.scoring,
    scoringChecked: true,
    settingsRead: true,
    tePremium: l.tePremium,
    ...sleeperFormat(l),
    auction: l.draftType === "auction",
    linear: l.draftType === "linear",
    budget: l.budget,
    slot: l.slot !== null && l.slot > 0 ? Math.min(l.slot, fitTeams(l.teams)) : 0,
    rookie:
      l.rookieDraft === true
        ? { id, rounds: l.draftRounds ?? 0, picks: l.myPicks ?? [] }
        : undefined,
  };
}

/** Only the lineup and passing touchdown of a Sleeper read (for a setup filled in before
 * these were read). */
export function sleeperFormat(
  l: LeagueFormat,
): Pick<LeagueSetup, "slots" | "passTd" | "formatRead" | "defenders"> {
  return {
    defenders: l.defenders ?? 0,
    slots: sleeperSlots(l) ?? usualSlots(l),
    passTd: passTdFrom(l.passTd).value,
    formatRead: true,
  };
}

/** The usual lineup with the league's quarterback lineup, flex, bench and kicker. */
function usualSlots(l: LeagueFormat): Slots {
  const slots = withSlots(cleanSlots(undefined), {
    lineup: l.lineup,
    flex: l.flex,
    bench: l.bench,
  });
  return l.kicker ? slots : { ...slots, K: 0 };
}

const UNREAD_WORDS: Record<YahooSetupOut["unread"][number], string> = {
  slot: "your draft spot",
  draft_date: "the draft's date",
  budget: "the auction budget ($200 is used)",
};

/** The words after a Yahoo fill, naming what Yahoo didn't say. */
export function yahooFillNote(read: YahooSetupOut): string {
  const unread = read.unread.map((u) => UNREAD_WORDS[u]);
  const left = read.scoringNotRead;
  return [
    sleeperFillNote(read.league, "Yahoo"),
    unread.length === 0 ? "" : `Yahoo didn't say ${listed(unread)}.`,
    left === 0
      ? ""
      : `These pages leave out ${left} of your league's scoring ${left === 1 ? "rule" : "rules"}.`,
  ]
    .filter((part) => part !== "")
    .join(" ");
}

/** The setup a Yahoo league read gives: the same facts as Sleeper's, from Yahoo. */
export function setupFromYahoo(read: YahooSetupOut, id: string): Partial<LeagueSetup> {
  const name = read.leagueName.trim().slice(0, MAX_LEAGUE_NAME);
  return {
    ...setupFromSleeper(read.league, id),
    source: name === "" ? { kind: "yahoo", id } : { kind: "yahoo", id, name },
  };
}
