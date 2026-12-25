/**
 * What the "Get ready" list on the Prep board knows, and the words it says.
 *
 * Everything here is a fact this browser already holds: when the league was read and the
 * draft date it came with (ESPN's kept read, or the Sleeper league the page filled in from),
 * the setup, the last cheat sheet printed for the league (with the spot, size, scoring and
 * date it was printed for) and the last finished practice draft. When a real draft room was
 * last read on this account is asked of our own server. Nothing is asked of ESPN
 * or Sleeper for it. What can't be known is never ticked: the line says what to do.
 */
import type { TextStore } from "../dashboard/remembered";
import type { Reading } from "./draft-reading";
import {
  lineupOf,
  scoringWords,
  type Lineup,
  type LeagueSetup,
  type Scoring,
  type Source,
} from "./league-setup";

export const READY_KEY = "ontheclock.ready.v1";
const MAX_LEAGUES = 10;
const MAX_PRACTICING = 5;
const DAY = 86_400_000;
/** A practice draft or printed sheet older than this is last season's: not counted. */
const STALE_DAYS = 60;
/** A printed sheet this old is printed again: the player numbers in it move. */
const REPRINT_DAYS = 7;
/** A read older than this is called old (the extension reads again whenever ESPN is opened). */
const OLD_READ_DAYS = 7;

/** What was read of a league: its draft date (epoch ms) and when it was read. */
export interface Facts {
  readonly dateMs: number | null;
  readonly readAt: number | null;
  /** True once the league's draft has started or is over (the list is not shown then). */
  readonly drafted: boolean;
}

/** What a printed sheet was made for. */
export interface Printed {
  readonly at: number;
  readonly spot: number;
  readonly teams: number;
  readonly scoring: Scoring;
  readonly dateMs: number | null;
  readonly auction: boolean;
  readonly lineup: Lineup;
}

export interface ReadyStore {
  readonly facts: Readonly<Record<string, Facts>>;
  readonly printed: Readonly<Record<string, Printed>>;
  readonly practiced: Readonly<Record<string, number>>;
  /** The league each practice draft was started for, until it finishes. */
  readonly practicing: Readonly<Record<string, string>>;
}

export const EMPTY: ReadyStore = { facts: {}, printed: {}, practiced: {}, practicing: {} };

/** The key a league's facts are kept under, or null for settings that were only typed. */
export function leagueKey(source: Source): string | null {
  return source.kind === "typed" ? null : `${source.kind}:${source.id}`;
}

const isRecord = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null;
const isTime = (v: unknown): v is number =>
  typeof v === "number" && Number.isFinite(v) && v > 1.5e12 && v < 4.1e12;
const timeOrNull = (v: unknown): number | null => (isTime(v) ? v : null);
const KEY_FORM = /^(espn|sleeper):\d{1,25}$/;
const isScoring = (v: unknown): v is Scoring => v === "ppr" || v === "half" || v === "std";

function factsOf(v: unknown): Facts | null {
  return isRecord(v)
    ? { dateMs: timeOrNull(v.dateMs), readAt: timeOrNull(v.readAt), drafted: v.drafted === true }
    : null;
}

function printedOf(v: unknown): Printed | null {
  if (!isRecord(v) || !isTime(v.at) || !isScoring(v.scoring)) return null;
  const { spot, teams } = v;
  if (typeof spot !== "number" || typeof teams !== "number") return null;
  const lineup = v.lineup === "sf" || v.lineup === "2qb" ? v.lineup : "1qb";
  return {
    at: v.at,
    spot,
    teams,
    scoring: v.scoring,
    dateMs: timeOrNull(v.dateMs),
    auction: v.auction === true,
    lineup,
  };
}

/** `map` with `key` set as the newest entry (last), and only the newest `max` kept: the
 * oldest go first, so the league in use is never the one dropped. */
function putNewest<T>(
  map: Readonly<Record<string, T>>,
  key: string,
  value: T,
  max: number,
): Record<string, T> {
  const entries: [string, T][] = Object.entries(map).filter(([k]) => k !== key);
  entries.push([key, value]);
  return Object.fromEntries(entries.slice(-max));
}

/** The good entries of `raw`, keyed by league: the newest ten (they were written oldest
 * first). */
function mapOf<T>(raw: unknown, take: (v: unknown) => T | null): Record<string, T> {
  const good: [string, T][] = [];
  if (isRecord(raw)) {
    for (const [key, value] of Object.entries(raw)) {
      const got = KEY_FORM.test(key) ? take(value) : null;
      if (got !== null) good.push([key, got]);
    }
  }
  return Object.fromEntries(good.slice(-MAX_LEAGUES));
}

function practicingOf(raw: unknown): Record<string, string> {
  const good: [string, string][] = [];
  if (isRecord(raw)) {
    for (const [draft, key] of Object.entries(raw)) {
      if (/^practice-[0-9a-f]{32}$/.test(draft) && typeof key === "string" && KEY_FORM.test(key)) {
        good.push([draft, key]);
      }
    }
  }
  return Object.fromEntries(good.slice(-MAX_PRACTICING));
}

/** What this browser kept, checked field by field (a bad entry is left out). */
export function loadReady(store: TextStore): ReadyStore {
  try {
    const raw: unknown = JSON.parse(store.getItem(READY_KEY) ?? "null");
    if (!isRecord(raw)) return EMPTY;
    return {
      facts: mapOf(raw.facts, factsOf),
      printed: mapOf(raw.printed, printedOf),
      practiced: mapOf(raw.practiced, timeOrNull),
      practicing: practicingOf(raw.practicing),
    };
  } catch {
    return EMPTY;
  }
}

function save(store: TextStore, next: ReadyStore): ReadyStore {
  try {
    store.setItem(READY_KEY, JSON.stringify(next));
  } catch {
    // Private browsing or a full store: this visit keeps it, the next starts again.
  }
  return next;
}

export function rememberFacts(store: TextStore, key: string, facts: Facts): ReadyStore {
  const was = loadReady(store);
  return save(store, { ...was, facts: putNewest(was.facts, key, facts, MAX_LEAGUES) });
}

export function rememberPrinted(store: TextStore, key: string, printed: Printed): ReadyStore {
  const was = loadReady(store);
  return save(store, { ...was, printed: putNewest(was.printed, key, printed, MAX_LEAGUES) });
}

/** A practice draft was started for a league (so finishing it can be told). */
export function rememberPracticeStart(store: TextStore, draftId: string, key: string): void {
  const was = loadReady(store);
  save(store, { ...was, practicing: putNewest(was.practicing, draftId, key, MAX_PRACTICING) });
}

/** A practice draft finished: the league it was for has had its practice. */
export function rememberPracticeDone(store: TextStore, draftId: string, now: number): void {
  const was = loadReady(store);
  const key = was.practicing[draftId];
  if (key === undefined) return;
  const { [draftId]: _gone, ...rest } = was.practicing;
  save(store, {
    ...was,
    practiced: putNewest(was.practiced, key, now, MAX_LEAGUES),
    practicing: rest,
  });
}

/** The league a practice draft's settings name (`espn:123`, `sleeper:456`), or null. */
export function leagueOfPractice(settings: {
  readonly espnLeague?: string | undefined;
  readonly sleeperLeague?: string | undefined;
}): string | null {
  const id = (v: string | undefined): boolean => v !== undefined && /^\d{1,25}$/.test(v);
  if (id(settings.espnLeague)) return `espn:${settings.espnLeague}`;
  if (id(settings.sleeperLeague)) return `sleeper:${settings.sleeperLeague}`;
  return null;
}

/** What a sheet made from `settings` is for. `spot` is 0 when the sheet had to assume pick 1.
 * Taken from the sheet that was made, not from the setup at the moment Print is pressed. */
export function printedFor(
  settings: {
    readonly teams: number;
    readonly scoring: Scoring;
    readonly lineup: Lineup;
    readonly auction: boolean;
  },
  spot: number,
  facts: Facts | undefined,
  now: number,
): Printed {
  return {
    at: now,
    spot,
    teams: settings.teams,
    scoring: settings.scoring,
    dateMs: facts?.dateMs ?? null,
    auction: settings.auction,
    lineup: settings.lineup,
  };
}

// ------------------------------------------------------------------ the words

export type Mark = "done" | "todo" | "warn";

export interface Item {
  readonly mark: Mark;
  readonly text: string;
  /** A page to go to for it ("Practice", "Print again"). */
  readonly link?: { readonly href: string; readonly label: string };
  /** Worth doing, but the draft works without it: not counted as left to do. */
  readonly optional?: true;
}

export interface Ready {
  /** The draft date line ("Your draft: Sat 28 Aug, 7:00 PM"), or what is known of it. Empty
   * when the league was never read here: "no date" is only said of a league that was read. */
  readonly date: string;
  /** False when nothing was read of this league in this browser yet: the counts below are
   * then what is left to do, not what was found wanting. */
  readonly checked: boolean;
  readonly items: readonly Item[];
  /** Nothing is left to do: the list is shown folded up. */
  readonly done: boolean;
  /** False once the draft has started or its date is past: the list is no longer shown. */
  readonly show: boolean;
}

export interface ReadyInput {
  readonly setup: LeagueSetup;
  readonly facts: Facts | undefined;
  readonly printed: Printed | undefined;
  readonly practicedAt: number | undefined;
  readonly now: number;
  /** The last draft room read for the league's platform: null for never, left out when
   * that isn't known. */
  readonly room?: Reading | null;
  /** The reader's time zone (undefined: the browser's own). */
  readonly timeZone?: string;
}

const PRACTICE = { href: "/app/practice/", label: "Practice" };
const SHEET = { href: "/app/cheatsheet/", label: "Make the sheet" };
const SHEET_AGAIN = { href: "/app/cheatsheet/", label: "Print again" };

/** The calendar day of `ms` in the reader's time zone, as a day count. */
function dayOf(ms: number, timeZone?: string): number {
  const text = new Intl.DateTimeFormat("en-CA", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    ...(timeZone === undefined ? {} : { timeZone }),
  }).format(new Date(ms));
  const [y, m, d] = text.split("-").map(Number);
  return Math.round(Date.UTC(y ?? 1970, (m ?? 1) - 1, d ?? 1) / DAY);
}

/** Whole calendar days from `from` to `to` in the reader's time zone (negative: before). */
export function daysBetween(from: number, to: number, timeZone?: string): number {
  return dayOf(to, timeZone) - dayOf(from, timeZone);
}

/** "today", "yesterday", "3 days ago": calendar days, not blocks of 24 hours. */
export function ago(then: number, now: number, timeZone?: string): string {
  const days = daysBetween(then, now, timeZone);
  if (days <= 0) return "today";
  return days === 1 ? "yesterday" : `${days} days ago`;
}

/** "Sat, Aug 28, 7:00 PM CDT" in the reader's time zone. */
export function dateWords(ms: number, timeZone?: string): string {
  return new Date(ms).toLocaleString("en-US", {
    weekday: "short",
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
    timeZoneName: "short",
    ...(timeZone === undefined ? {} : { timeZone }),
  });
}

const platformName = (setup: LeagueSetup): string =>
  setup.source.kind === "sleeper" ? "Sleeper" : "ESPN";

function dateLine(input: ReadyInput): string {
  const { setup, facts, now, timeZone } = input;
  const who = platformName(setup);
  if (facts === undefined) return "";
  const ms = facts.dateMs ?? null; // a read with no date may leave it out
  if (ms === null) return `No date set on ${who} yet`;
  const text = dateWords(ms, timeZone);
  if (now > ms) return `The draft date on ${who}, ${text}, has passed`;
  const days = daysBetween(now, ms, timeZone);
  const when = days <= 0 ? "today" : days === 1 ? "tomorrow" : `in ${days} days`;
  return `Your draft: ${text} (${when})`;
}

function readItem(input: ReadyInput): Item {
  const { setup, facts, now, timeZone } = input;
  const who = platformName(setup);
  if (!setup.settingsRead) {
    return {
      mark: "todo",
      text: `This league's settings weren't read: fill them in under Change.`,
    };
  }
  if (facts === undefined || facts.readAt === null) {
    return {
      mark: "todo",
      text:
        who === "ESPN"
          ? "No read of this league from ESPN yet: open it on ESPN in Chrome with Handcuff on."
          : "How old the read of this league is isn't known, and neither is its draft date: use Change, then Fill in from Sleeper.",
    };
  }
  const old = now - facts.readAt > OLD_READ_DAYS * DAY;
  return old
    ? {
        mark: "warn",
        text: `League last read from ${who} ${ago(facts.readAt, now, timeZone)}: ${
          who === "ESPN"
            ? "open it on ESPN to read it again."
            : "use Change, then Fill in from Sleeper, to read it again."
        }`,
      }
    : { mark: "done", text: `League read from ${who} ${ago(facts.readAt, now, timeZone)}` };
}

function settingsItems(input: ReadyInput): readonly Item[] {
  const { setup } = input;
  const out: Item[] = [
    setup.settingsRead && setup.scoringChecked
      ? { mark: "done", text: `Scoring and lineup set: ${scoringWords(setup.scoring)}` }
      : { mark: "todo", text: "Scoring isn't confirmed: open Change and check it." },
  ];
  if (!setup.auction) {
    out.push(
      setup.slot > 0
        ? { mark: "done", text: `Your draft spot: pick ${setup.slot} of ${setup.teams}` }
        : {
            mark: "todo",
            text: "Your draft spot isn't set: set it under Change once ESPN or your league has set the order.",
          },
    );
  }
  return out;
}

const KIND = ["a snake draft", "an auction"] as const;
const LINEUP: Record<Lineup, string> = { "1qb": "1 QB", sf: "superflex", "2qb": "2 QB" };

/** What changed since the sheet was printed ("draft spot was 5, now 10"), or "". */
export function changedSince(input: ReadyInput, printed: Printed): string {
  const { setup, facts } = input;
  const parts: string[] = [];
  if (!setup.auction && printed.spot !== setup.slot) {
    parts.push(`draft spot was ${printed.spot || "not known"}, now ${setup.slot || "not known"}`);
  }
  if (printed.teams !== setup.teams) parts.push(`teams were ${printed.teams}, now ${setup.teams}`);
  if (printed.auction !== setup.auction) {
    parts.push(`draft type was ${KIND[+printed.auction]}, now ${KIND[+setup.auction]}`);
  }
  const lineup = lineupOf(setup.slots);
  if (printed.lineup !== lineup) {
    parts.push(`lineup was ${LINEUP[printed.lineup]}, now ${LINEUP[lineup]}`);
  }
  if (printed.scoring !== setup.scoring) {
    parts.push(`scoring was ${scoringWords(printed.scoring)}, now ${scoringWords(setup.scoring)}`);
  }
  const now = facts?.dateMs ?? null;
  if (now !== null && printed.dateMs !== null && now !== printed.dateMs) {
    parts.push(
      `draft date was ${dateWords(printed.dateMs, input.timeZone)}, now ${dateWords(now, input.timeZone)}`,
    );
  }
  return parts.join("; ");
}

function sheetItem(input: ReadyInput): Item {
  const { now, timeZone } = input;
  const printed = input.printed;
  // A sheet from last season is not this season's.
  if (printed === undefined || now - printed.at > STALE_DAYS * DAY) {
    return { mark: "todo", text: "Cheat sheet not printed yet.", link: SHEET };
  }
  const when = ago(printed.at, now, timeZone);
  const changed = changedSince(input, printed);
  if (changed !== "") {
    return {
      mark: "warn",
      text: `Changed since you printed the sheet ${when}: ${changed}.`,
      link: SHEET_AGAIN,
    };
  }
  if (daysBetween(printed.at, now, timeZone) >= REPRINT_DAYS) {
    return {
      mark: "warn",
      text: `Cheat sheet printed ${when}: the player numbers move, so print it again close to the draft.`,
      link: SHEET_AGAIN,
    };
  }
  return { mark: "done", text: `Cheat sheet printed ${when}` };
}

function practiceItem(input: ReadyInput): Item {
  const { practicedAt, now, setup, timeZone } = input;
  // A practice draft from last season doesn't count for this one.
  if (practicedAt !== undefined && now - practicedAt <= STALE_DAYS * DAY) {
    return { mark: "done", text: `Practice draft finished ${ago(practicedAt, now, timeZone)}` };
  }
  const from = setup.auction || setup.slot === 0 ? "" : ` from pick ${setup.slot}`;
  return { mark: "todo", text: `No finished practice draft yet${from}.`, link: PRACTICE };
}

const ROOM_HELP = { href: "/app/guide/#draft", label: "Test it in a mock draft" };

/** Proof that this account's computer has read a draft room, or how to get it (#1358). A
 * Sleeper draft can be followed without the extension, so there it is optional. */
function roomItem(input: ReadyInput, room: Reading | null): Item {
  const { setup, now, timeZone } = input;
  const who = platformName(setup);
  const a = who === "ESPN" ? "an ESPN" : "a Sleeper";
  if (room !== null && now - room.at <= STALE_DAYS * DAY) {
    // No pick count: it is written at the first pick and then at most once a minute, so
    // a short try would say fewer than were read.
    return {
      mark: "done",
      text: `Your computer read ${a} draft room ${ago(room.at, now, timeZone)}`,
    };
  }
  const found =
    room === null
      ? `No ${who} draft room read on your account yet.`
      : `Your computer last read ${a} draft room ${ago(room.at, now, timeZone)}.`;
  return who === "ESPN"
    ? { mark: "todo", text: found, link: ROOM_HELP }
    : { mark: "todo", optional: true, text: `Optional: ${found}`, link: ROOM_HELP };
}

/** The list for a league that was chosen (not typed). */
export function readyList(input: ReadyInput): Ready {
  const date = dateLine(input);
  const ms = input.facts?.dateMs ?? null;
  const past = ms !== null && input.now > ms + DAY;
  const drafted = input.facts?.drafted === true;
  const items = [
    readItem(input),
    ...settingsItems(input),
    ...(input.room === undefined ? [] : [roomItem(input, input.room)]),
    practiceItem(input),
    sheetItem(input),
  ];
  return {
    date,
    checked: input.facts !== undefined,
    items,
    done: items.every((i) => i.mark === "done" || i.optional === true),
    show: !past && !drafted,
  };
}
