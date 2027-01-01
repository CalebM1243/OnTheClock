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
import { daysBetween } from "../core/days";
import type { Reading } from "./draft-reading";
import { canPractice, type Shape } from "./can-practice";
import type { KeepersDone } from "./league-kind";
import {
  lineupOf,
  scoringWords,
  type Lineup,
  type LeagueSetup,
  type Scoring,
  type Source,
  isScoring,
  LINEUP_WORDS,
} from "./league-setup";

export const READY_KEY = "ontheclock.ready.v1";
const MAX_LEAGUES = 10;
const MAX_PRACTICING = 5;
const DAY = 86_400_000;

export { daysBetween };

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
  /** The league's real size, when the read says; kept with its shape, not here. */
  readonly teams?: number | undefined;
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
  /** The size of each league, where a read said. */
  readonly shapes: Readonly<Record<string, Shape>>;
}

export const EMPTY: ReadyStore = {
  facts: {},
  printed: {},
  practiced: {},
  practicing: {},
  shapes: {},
};

/** The key a league's facts are kept under, or null for settings that were only typed. */
export function leagueKey(source: Source): string | null {
  return source.kind === "typed" ? null : `${source.kind}:${source.id}`;
}

const isRecord = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null;
export const isTime = (v: unknown): v is number =>
  typeof v === "number" && Number.isFinite(v) && v > 1.5e12 && v < 4.1e12;
const timeOrNull = (v: unknown): number | null => (isTime(v) ? v : null);
const KEY_FORM = /^(espn|sleeper|yahoo):\d{1,25}$/;

function factsOf(v: unknown): Facts | null {
  return isRecord(v)
    ? { dateMs: timeOrNull(v.dateMs), readAt: timeOrNull(v.readAt), drafted: v.drafted === true }
    : null;
}

function shapeOf(v: unknown): Shape | null {
  if (!isRecord(v)) return null;
  // The kind is kept in one place, league-kind.ts.
  const { teams } = v;
  return typeof teams === "number" && Number.isInteger(teams) && teams > 0 ? { teams } : {};
}

export function printedOf(v: unknown): Printed | null {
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
      shapes: mapOf(raw.shapes, shapeOf),
    };
  } catch {
    return EMPTY;
  }
}

const watchers = new Set<() => void>();

/** Told after anything here is saved, for a part of the page that stands outside the one
 * that read it. Returns how to stop. */
export function onReadySaved(told: () => void): () => void {
  watchers.add(told);
  return () => void watchers.delete(told);
}

function save(store: TextStore, next: ReadyStore): ReadyStore {
  try {
    store.setItem(READY_KEY, JSON.stringify(next));
  } catch {
    // Private browsing or a full store: this visit keeps it, the next starts again.
  }
  for (const told of watchers) told();
  return next;
}

export function rememberFacts(store: TextStore, key: string, read: Facts): ReadyStore {
  const { teams, ...facts } = read;
  if (teams !== undefined) rememberShape(store, key, { teams });
  const was = loadReady(store);
  return save(store, { ...was, facts: putNewest(was.facts, key, facts, MAX_LEAGUES) });
}

/** Keeps a league's size; a read that didn't say it leaves it as it was. */
export function rememberShape(store: TextStore, key: string, shape: Shape): void {
  const was = loadReady(store);
  const next = { ...was.shapes[key], ...shapeOf(shape) };
  if (next.teams === undefined) return;
  save(store, { ...was, shapes: putNewest(was.shapes, key, next, MAX_LEAGUES) });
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

/** A practice draft finished: the league it was for has had its practice. Returns that
 * league, the first time the finish is told. */
export function rememberPracticeDone(
  store: TextStore,
  draftId: string,
  now: number,
): string | undefined {
  const was = loadReady(store);
  const key = was.practicing[draftId];
  if (key === undefined) return undefined;
  const { [draftId]: _gone, ...rest } = was.practicing;
  save(store, {
    ...was,
    practiced: putNewest(was.practiced, key, now, MAX_LEAGUES),
    practicing: rest,
  });
  return key;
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

/** "note" says how things stand where there is nothing to do yet: never counted. */
export type Mark = "done" | "todo" | "warn" | "note";

/** A place in the Change panel that puts an item right: the way to fill the league in, or
 * one field. */
export type Fix = "fill" | "league" | "scoring" | "slot";

export interface Item {
  readonly mark: Mark;
  readonly text: string;
  /** Opens the Change panel at the field that settles it ("Set it"). */
  readonly fix?: { readonly at: Fix; readonly label: string };
  /** A page to go to for it ("Practice", "Print again"). */
  readonly link?: { readonly href: string; readonly label: string };
  /** What to do, for a row that is itself the way to do it (LeftToDo.tsx). */
  readonly task?: string;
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
  readonly shape?: Shape | undefined;
  /** What is known of a keeper league's keepers. */
  readonly keepers?: KeepersDone | undefined;
  readonly printed: Printed | undefined;
  readonly practicedAt: number | undefined;
  readonly now: number;
  /** The last draft room read for the league's platform: null for never, left out when
   * that isn't known. */
  readonly room?: Reading | null;
  /** How many players are on My list; left out when that isn't known. */
  readonly listed?: number;
  /** How many rounds of this league's plan have a player; left out when that isn't known. */
  readonly planned?: number;
  /** The reader's time zone (undefined: the browser's own). */
  readonly timeZone?: string;
}

const PRACTICE = { href: "/app/practice/", label: "Practice this draft" };
const SHEET = { href: "/app/cheatsheet/", label: "Print your cheat sheet" };
const SHEET_AGAIN = { href: "/app/cheatsheet/", label: "Print again" };

/** Something the person can do now: what the count on every page counts. */
export const isOpen = (item: Item): boolean =>
  (item.mark === "todo" || item.mark === "warn") && item.optional !== true;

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

/** "Sat, Aug 28" in the reader's time zone. */
export function dayWords(ms: number): string {
  return new Date(ms).toLocaleDateString("en-US", {
    weekday: "short",
    month: "short",
    day: "numeric",
  });
}

const platformName = (setup: LeagueSetup): string =>
  setup.source.kind === "sleeper" ? "Sleeper" : setup.source.kind === "yahoo" ? "Yahoo" : "ESPN";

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
      text: "This league's settings weren't read: the numbers are only a starting guess.",
      fix: { at: "fill", label: "Fill them in" },
    };
  }
  if (facts === undefined || facts.readAt === null) {
    return who === "ESPN"
      ? {
          mark: "todo",
          text: "We haven't read this league yet: open it on ESPN in Chrome with Handcuff on.",
        }
      : {
          mark: "todo",
          text: "We don't know when this league was last read, or its draft date.",
          fix: { at: "fill", label: `Fill in from ${who}` },
        };
  }
  const last = `League last read from ${who} ${ago(facts.readAt, now, timeZone)}`;
  if (now - facts.readAt > OLD_READ_DAYS * DAY) {
    return who === "ESPN"
      ? { mark: "warn", text: `${last}: open it on ESPN to read it again.` }
      : { mark: "warn", text: `${last}.`, fix: { at: "fill", label: "Read it again" } };
  }
  return { mark: "done", text: `League read from ${who} ${ago(facts.readAt, now, timeZone)}` };
}

/** What the settings themselves have and lack: the scoring and the draft spot. */
export function setupItems(setup: LeagueSetup): readonly Item[] {
  const out: Item[] = [
    setup.settingsRead && setup.scoringChecked
      ? { mark: "done", text: `Scoring and lineup set: ${scoringWords(setup.scoring)}` }
      : {
          mark: "todo",
          text: "Scoring isn't confirmed: it wasn't read from your league.",
          fix: { at: "scoring", label: "Check it" },
        },
  ];
  // Settings that weren't read say nothing about the order: filling them in comes first.
  if (setup.auction || (setup.slot === 0 && !setup.settingsRead)) return out;
  out.push(
    setup.slot > 0
      ? { mark: "done", text: `Your draft spot: pick ${setup.slot} of ${setup.teams}` }
      : {
          mark: "note",
          text: `Your league hasn't set the draft order yet. Set your spot once ${platformName(setup)} has the order.`,
          fix: { at: "slot", label: "Set it" },
        },
  );
  return out;
}

const KIND = ["a snake draft", "an auction"] as const;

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
    parts.push(`lineup was ${LINEUP_WORDS[printed.lineup]}, now ${LINEUP_WORDS[lineup]}`);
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
      text: `Changed since you printed your cheat sheet ${when}: ${changed}.`,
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

const KEEPERS = { href: "/app/keepers/#fill", label: "Choose them" };

/** The one job that changes a keeper league's whole draft. */
function keeperItem(input: ReadyInput): Item {
  const { now, timeZone, keepers } = input;
  const kept = keepers?.kept;
  if (kept !== undefined) {
    const players = kept === 1 ? "player is" : "players are";
    return { mark: "done", text: `${kept} ${players} kept in your league` };
  }
  // Worked out last season is not this season's.
  if (keepers?.at !== undefined && now - keepers.at <= STALE_DAYS * DAY) {
    return { mark: "done", text: `Keepers worked out ${ago(keepers.at, now, timeZone)}` };
  }
  return {
    mark: "todo",
    text: "Choose your keepers.",
    task: "Choose your keepers",
    link: KEEPERS,
  };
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

/** My list is one for the account, so it ticks for every league. Worth making, not needed. */
function listItem(listed: number): Item {
  const href = listed > 0 ? "/app/board/#my-list" : "/app/this-or-that/";
  return listed > 0
    ? {
        mark: "done",
        optional: true,
        text: `${listed} ${listed === 1 ? "player" : "players"} on your list`,
        link: { href, label: "See it" },
      }
    : {
        mark: "todo",
        optional: true,
        task: "Make your list",
        text: "Optional: pick between two players at a time, or star them on the Board.",
        link: { href, label: "Make it" },
      };
}

/** Rounds with a player that make a plan. */
const PLANNED = 3;

function plannedSoFar(planned: number, auction: boolean): string {
  if (planned === 0)
    return auction
      ? "choose what to spend on each roster spot, and on whom."
      : "choose who to take in each round.";
  return auction
    ? `${planned} roster ${planned === 1 ? "spot has" : "spots have"} a player so far. Choose for at least ${PLANNED}.`
    : `${planned} ${planned === 1 ? "round" : "rounds"} planned so far. Plan at least ${PLANNED}.`;
}

/** A plan is one a league. Worth making, not needed. */
function planItem(planned: number, auction: boolean): Item {
  const href = "/app/board/#my-plan";
  return planned >= PLANNED
    ? {
        mark: "done",
        optional: true,
        text: `Plan for ${planned} ${auction ? "roster spots" : "rounds"}`,
        link: { href, label: "See it" },
      }
    : {
        mark: "todo",
        optional: true,
        task: auction ? "Plan your money" : "Plan your picks",
        // Started and still open: say what is missing, or it looks as if the picks were lost.
        text: `Optional: ${plannedSoFar(planned, auction)}`,
        link: { href, label: "Plan" },
      };
}

/** The list for a league that was chosen (not typed). */
export function readyList(input: ReadyInput): Ready {
  const date = dateLine(input);
  const ms = input.facts?.dateMs ?? null;
  const past = ms !== null && input.now > ms + DAY;
  const drafted = input.facts?.drafted === true;
  const { setup } = input;
  // Scoring nobody confirmed bends every number here, so it leads; settings that weren't
  // read at all are filled in first, which brings the scoring along.
  const first = setup.settingsRead && !setup.scoringChecked;
  const [scoring, ...spot] = setupItems(setup);
  const read = readItem(input);
  const items = [
    ...(scoring === undefined ? [read] : first ? [scoring, read] : [read, scoring]),
    ...spot,
    ...(input.shape?.kind === "keeper" ? [keeperItem(input)] : []),
    ...(input.listed === undefined ? [] : [listItem(input.listed)]),
    ...(input.planned === undefined ? [] : [planItem(input.planned, setup.auction)]),
    ...(input.room === undefined ? [] : [roomItem(input, input.room)]),
    // Never a next step for a league no practice draft can copy (#1566).
    ...(canPractice(input.shape) ? [practiceItem(input)] : []),
    sheetItem(input),
  ];
  return {
    date,
    checked: input.facts !== undefined,
    items,
    done: !items.some(isOpen),
    show: !past && !drafted,
  };
}
