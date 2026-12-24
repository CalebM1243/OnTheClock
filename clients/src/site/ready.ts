/**
 * What the "Get ready" list on the Prep board knows, and the words it says.
 *
 * Everything here is a fact this browser already holds: when the league was read and the
 * draft date it came with (ESPN's kept read, or the Sleeper league the page filled in from),
 * the setup, the last cheat sheet printed for the league (with the spot, size, scoring and
 * date it was printed for) and the last finished practice draft. Nothing is asked of ESPN
 * or Sleeper for it. What can't be known is never ticked: the line says what to do.
 */
import type { TextStore } from "../dashboard/remembered";
import { scoringWords, type LeagueSetup, type Scoring, type Source } from "./league-setup";

export const READY_KEY = "ontheclock.ready.v1";
const MAX_LEAGUES = 10;
const DAY = 86_400_000;
/** A read older than this is called old (the extension reads again whenever ESPN is opened). */
const OLD_READ_DAYS = 7;

/** What was read of a league: its draft date (epoch ms) and when it was read. */
export interface Facts {
  readonly dateMs: number | null;
  readonly readAt: number | null;
}

/** What a printed sheet was made for. */
export interface Printed {
  readonly at: number;
  readonly spot: number;
  readonly teams: number;
  readonly scoring: Scoring;
  readonly dateMs: number | null;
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
  return isRecord(v) ? { dateMs: timeOrNull(v.dateMs), readAt: timeOrNull(v.readAt) } : null;
}

function printedOf(v: unknown): Printed | null {
  if (!isRecord(v) || !isTime(v.at) || !isScoring(v.scoring)) return null;
  const { spot, teams } = v;
  if (typeof spot !== "number" || typeof teams !== "number") return null;
  return { at: v.at, spot, teams, scoring: v.scoring, dateMs: timeOrNull(v.dateMs) };
}

/** The good entries of `raw`, keyed by league, at most ten. */
function mapOf<T>(raw: unknown, take: (v: unknown) => T | null): Record<string, T> {
  const out: Record<string, T> = {};
  if (!isRecord(raw)) return out;
  for (const [key, value] of Object.entries(raw).slice(0, MAX_LEAGUES * 2)) {
    const got = KEY_FORM.test(key) ? take(value) : null;
    if (got !== null && Object.keys(out).length < MAX_LEAGUES) out[key] = got;
  }
  return out;
}

function practicingOf(raw: unknown): Record<string, string> {
  const out: Record<string, string> = {};
  if (!isRecord(raw)) return out;
  for (const [draft, key] of Object.entries(raw).slice(0, 5)) {
    if (/^practice-[0-9a-f]{32}$/.test(draft) && typeof key === "string" && KEY_FORM.test(key)) {
      out[draft] = key;
    }
  }
  return out;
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
  return save(store, { ...was, facts: { ...was.facts, [key]: facts } });
}

export function rememberPrinted(store: TextStore, key: string, printed: Printed): ReadyStore {
  const was = loadReady(store);
  return save(store, { ...was, printed: { ...was.printed, [key]: printed } });
}

/** A practice draft was started for a league (so finishing it can be told). */
export function rememberPracticeStart(store: TextStore, draftId: string, key: string): void {
  const was = loadReady(store);
  save(store, { ...was, practicing: { ...was.practicing, [draftId]: key } });
}

/** A practice draft finished: the league it was for has had its practice. */
export function rememberPracticeDone(store: TextStore, draftId: string, now: number): void {
  const was = loadReady(store);
  const key = was.practicing[draftId];
  if (key === undefined) return;
  const { [draftId]: _gone, ...rest } = was.practicing;
  save(store, { ...was, practiced: { ...was.practiced, [key]: now }, practicing: rest });
}

/** What a sheet printed now is made for. */
export function printedNow(setup: LeagueSetup, facts: Facts | undefined, now: number): Printed {
  return {
    at: now,
    spot: setup.slot,
    teams: setup.teams,
    scoring: setup.scoring,
    dateMs: facts?.dateMs ?? null,
  };
}

// ------------------------------------------------------------------ the words

export type Mark = "done" | "todo" | "warn";

export interface Item {
  readonly mark: Mark;
  readonly text: string;
  /** A page to go to for it ("Practice", "Print again"). */
  readonly link?: { readonly href: string; readonly label: string };
}

export interface Ready {
  /** The draft date line ("Your draft: Sat 28 Aug, 7:00 PM"), or what is known of it. */
  readonly date: string;
  readonly items: readonly Item[];
  /** Nothing is left to do: the list is shown folded up. */
  readonly done: boolean;
  /** False once the draft is past: the list is no longer shown. */
  readonly show: boolean;
}

export interface ReadyInput {
  readonly setup: LeagueSetup;
  readonly facts: Facts | undefined;
  readonly printed: Printed | undefined;
  readonly practicedAt: number | undefined;
  readonly now: number;
  /** The reader's time zone (undefined: the browser's own). */
  readonly timeZone?: string;
}

const PRACTICE = { href: "/app/practice/", label: "Practice" };
const SHEET = { href: "/app/cheatsheet/", label: "Make the sheet" };
const SHEET_AGAIN = { href: "/app/cheatsheet/", label: "Print again" };

/** "today", "yesterday", "3 days ago". */
export function ago(then: number, now: number): string {
  const days = Math.floor((now - then) / DAY);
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
  const ms = facts?.dateMs ?? null;
  if (ms === null) return `No date set on ${who} yet`;
  const text = dateWords(ms, timeZone);
  if (now > ms) return `The draft date on ${who}, ${text}, has passed`;
  const days = Math.ceil((ms - now) / DAY);
  return `Your draft: ${text} (${days <= 1 ? "within a day" : `in ${days} days`})`;
}

function readItem(input: ReadyInput): Item {
  const { setup, facts, now } = input;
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
          ? "No read of this league from ESPN yet: open it on ESPN in Chrome with OnTheClock on."
          : "This league wasn't filled in from Sleeper: use Change, then Fill in from Sleeper.",
    };
  }
  const old = now - facts.readAt > OLD_READ_DAYS * DAY;
  return old
    ? {
        mark: "warn",
        text: `League last read from ${who} ${ago(facts.readAt, now)}: ${
          who === "ESPN"
            ? "open it on ESPN to read it again."
            : "use Change, then Fill in from Sleeper, to read it again."
        }`,
      }
    : { mark: "done", text: `League read from ${who} ${ago(facts.readAt, now)}` };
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

/** What changed since the sheet was printed ("draft spot was 5, now 10"), or "". */
export function changedSince(input: ReadyInput, printed: Printed): string {
  const { setup, facts } = input;
  const parts: string[] = [];
  if (!setup.auction && printed.spot !== setup.slot) {
    parts.push(`draft spot was ${printed.spot || "not known"}, now ${setup.slot || "not known"}`);
  }
  if (printed.teams !== setup.teams) parts.push(`teams were ${printed.teams}, now ${setup.teams}`);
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
  const { printed, now } = input;
  if (printed === undefined) {
    return { mark: "todo", text: "Cheat sheet not printed yet.", link: SHEET };
  }
  const changed = changedSince(input, printed);
  if (changed !== "") {
    return {
      mark: "warn",
      text: `Changed since you printed the sheet ${ago(printed.at, now)}: ${changed}.`,
      link: SHEET_AGAIN,
    };
  }
  return { mark: "done", text: `Cheat sheet printed ${ago(printed.at, now)}` };
}

function practiceItem(input: ReadyInput): Item {
  const { practicedAt, now, setup } = input;
  if (practicedAt !== undefined) {
    return { mark: "done", text: `Practice draft finished ${ago(practicedAt, now)}` };
  }
  const from = setup.auction || setup.slot === 0 ? "" : ` from pick ${setup.slot}`;
  return { mark: "todo", text: `No finished practice draft yet${from}.`, link: PRACTICE };
}

/** The list for a league that was chosen (not typed). */
export function readyList(input: ReadyInput): Ready {
  const date = dateLine(input);
  const ms = input.facts?.dateMs ?? null;
  const past = ms !== null && input.now > ms + DAY;
  const items = [readItem(input), ...settingsItems(input), practiceItem(input), sheetItem(input)];
  return {
    date,
    items,
    done: items.every((i) => i.mark === "done"),
    show: !past,
  };
}
