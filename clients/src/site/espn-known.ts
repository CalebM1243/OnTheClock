/**
 * What the extension has read of the person's ESPN leagues, from both copies the server
 * keeps: the waivers read (team count, lineup) and the practice read (name, draft order,
 * scoring, budget). The prep pages' "Your league" bar takes its settings from here, so a
 * league has one draft spot, one scoring and one name on every page. A failed read is an
 * empty list: what a page already has is never lost.
 */
import type { EspnLeagueKept } from "../core/api.gen";
import type { Slots } from "../cheatsheet/settings";
import type { TextStore } from "../dashboard/remembered";
import { loadEspnLeagues, request, type LeagueFetch } from "../league/load";
import {
  MAX_TEAMS,
  fitTeams,
  scoringWords,
  sizeNote,
  type LeagueSetup,
  type Scoring,
  isScoring,
} from "./league-setup";

export interface EspnKnown {
  readonly leagueId: string;
  readonly name: string | null;
  /** The person's own team's name; null or absent when ESPN's read doesn't say. */
  readonly yourTeam?: string | null;
  readonly teams: number | null;
  readonly slots: EspnLeagueKept["slots"];
  /** ESPN's draft spot for the person: null until ESPN sets a whole order (and always for
   * an auction). */
  readonly draftSlot: number | null;
  readonly scoring: Scoring | null;
  readonly tePremium: number | null;
  readonly passTd: 4 | 6 | null;
  readonly budget: number | null;
  /** Null when only the waivers read exists, which doesn't say. */
  readonly auction: boolean | null;
  /** True when the practice read is there: only then are a null spot or scoring ESPN's
   * own word ("not set", "fits none of the three") and not just "not read". */
  readonly read: boolean;
  /** When ESPN says the draft starts (epoch ms), or null when no date is set. */
  readonly draftDate: number | null;
  /** When the extension sent this league (epoch ms), or null when it isn't known. */
  readonly readAt: number | null;
  /** True once ESPN says the draft has started or is over. */
  readonly drafted: boolean;
  /** Set for a guillotine league, which only the waivers list says. */
  readonly guillotine?: true;
  /** The newer read has run out: this is the league as its last season ended. */
  readonly lastSeason?: true;
}

const LOAD_MS = 15_000;

const isRecord = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null;
const orNull = <T>(v: unknown, ok: (x: unknown) => x is T): T | null => (ok(v) ? v : null);
const isWhole = (v: unknown): v is number => typeof v === "number" && Number.isInteger(v) && v > 0;
const isText = (v: unknown): v is string => typeof v === "string" && v !== "";
const isNumber = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);
const isPassTd = (v: unknown): v is 4 | 6 => v === 4 || v === 6;

/** A practice read as the pages use it. Every field is checked: an older server leaves the
 * newer ones out, and what is missing is "not known", never a guess. */
function fromPractice(raw: unknown): EspnKnown | null {
  if (!isRecord(raw) || typeof raw.leagueId !== "string") return null;
  return {
    leagueId: raw.leagueId,
    name: orNull(raw.name, isText),
    yourTeam: orNull(raw.yourTeam, isText),
    teams: orNull(raw.teams, isWhole),
    slots: isRecord(raw.slots) ? raw.slots : {},
    draftSlot: orNull(raw.draftSlot, isWhole),
    scoring: orNull(raw.scoring, isScoring),
    tePremium: orNull(raw.tePremium, isNumber),
    passTd: orNull(raw.passTd, isPassTd),
    budget: orNull(raw.budget, isWhole),
    auction: typeof raw.draftType === "string" ? raw.draftType === "auction" : null,
    read: true,
    draftDate: orNull(raw.draftDate, isNumber),
    drafted: raw.drafted === true,
    readAt: isNumber(raw.readAgeSeconds)
      ? Date.now() - Math.max(0, raw.readAgeSeconds) * 1000
      : null,
  };
}

const fromKept = (k: EspnLeagueKept): EspnKnown => ({
  leagueId: k.leagueId,
  name: orNull(k.name, isText),
  teams: typeof k.teams === "number" ? k.teams : null,
  slots: isRecord(k.slots) ? k.slots : {},
  draftSlot: null,
  scoring: null,
  tePremium: null,
  passTd: null,
  budget: null,
  auction: null,
  read: false,
  draftDate: null,
  readAt: null,
  drafted: false,
  ...(k.guillotine ? { guillotine: true as const } : {}),
});

/** A draft spot past the size the pages use (an 18-team league's 18th) is "not known": the
 * pages would otherwise show and print a pick that isn't the person's. */
function spotWithinSize(l: EspnKnown): EspnKnown {
  const size = l.teams === null ? MAX_TEAMS : fitTeams(l.teams);
  return l.draftSlot !== null && l.draftSlot > size ? { ...l, draftSlot: null } : l;
}

/** Both copies of each league, merged by league id: the practice read's values win, the
 * waivers read's lineup stays when it has one (it is read every week). Leagues whose
 * season is over are left out. */
export function mergeKnown(
  kept: readonly EspnLeagueKept[],
  practice: unknown,
): readonly EspnKnown[] {
  const byId = new Map<string, EspnKnown>();
  for (const p of Array.isArray(practice) ? practice : []) {
    const known = fromPractice(p);
    if (known !== null) byId.set(known.leagueId, known);
  }
  for (const k of kept) {
    if (k.seasonOver) {
      byId.delete(k.leagueId); // a finished season is not offered, whichever copy there is
      continue;
    }
    const have = byId.get(k.leagueId);
    byId.set(
      k.leagueId,
      have === undefined
        ? fromKept(k)
        : {
            ...have,
            name: have.name ?? orNull(k.name, isText),
            teams: have.teams ?? k.teams,
            slots: Object.keys(k.slots).length > 0 ? k.slots : have.slots,
            ...(k.guillotine ? { guillotine: true as const } : {}),
          },
    );
  }
  return [...byId.values()]
    .filter((l) => l.teams !== null || Object.keys(l.slots).length > 0)
    .map(spotWithinSize);
}

/** The leagues read, and whether the server wanted a key (so the page can offer sign-in). */
export interface KnownRead {
  readonly leagues: readonly EspnKnown[];
  readonly needsKey: boolean;
}

/** Every ESPN league the extension has read for this person. Never throws. */
export async function loadKnownEspn(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
): Promise<readonly EspnKnown[]> {
  return (await loadKnownRead(fetchFn, baseUrl, token)).leagues;
}

/** As `loadKnownEspn`, and says when the waivers list wanted a key. */
export async function loadKnownRead(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
): Promise<KnownRead> {
  const [kept, practice] = await Promise.all([
    loadEspnLeagues(fetchFn, baseUrl, token, LOAD_MS),
    // The practice read: anything but a list is "nothing read" (`mergeKnown` checks it).
    request<unknown>(
      fetchFn,
      baseUrl,
      token,
      "/api/v1/practice/espn-leagues",
      async (answer) => (answer.status === 200 ? answer.json() : []),
      LOAD_MS,
    ),
  ]);
  return {
    leagues: mergeKnown(kept.kind === "ok" ? kept.leagues : [], practice),
    needsKey: kept.kind === "needs-key",
  };
}

/** The ESPN leagues whose newer read has run out, as their last season ended. For Practice
 * and Scouting alone. Never throws: a failed read is none. */
export async function loadLastSeason(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
): Promise<readonly EspnKnown[]> {
  const got = await request<unknown>(
    fetchFn,
    baseUrl,
    token,
    "/api/v1/practice/last-season",
    async (answer) => (answer.status === 200 ? answer.json() : []),
    LOAD_MS,
  );
  return mergeKnown([], got).map((l) => ({ ...l, lastSeason: true }));
}

export const NO_ORDER = "Draft spot not set on ESPN yet. If you know yours, set it under Change.";

/** The setup fields a league read gives: only what ESPN said. The draft spot is ESPN's own
 * or "not known" (0), never the last league's; scoring stays "check this" unless ESPN's
 * numbers are exactly one of the three. */
export function setupFromKnown(known: EspnKnown, setup: LeagueSetup): Partial<LeagueSetup> {
  const name = (known.name ?? "").trim();
  return {
    source:
      name === ""
        ? { kind: "espn", id: known.leagueId }
        : { kind: "espn", id: known.leagueId, name },
    platform: "espn",
    defenders: 0, // ESPN's lineup is read without defenders
    teams: known.teams === null ? setup.teams : fitTeams(known.teams),
    ...(known.teams === null ? {} : { leagueTeams: known.teams }),
    ...(known.guillotine === true ? { formatName: "guillotine" } : {}),
    slot: known.draftSlot ?? 0,
    ...(known.scoring === null
      ? { scoringChecked: false }
      : { scoring: known.scoring, scoringChecked: true }),
    ...(known.tePremium === null ? {} : { tePremium: known.tePremium }),
    ...(known.passTd === null ? {} : { passTd: known.passTd }),
    ...(known.auction === null ? {} : { auction: known.auction }),
    ...(known.budget === null ? {} : { budget: known.budget }),
    ...(Object.keys(known.slots).length > 0 ? { slots: known.slots } : {}),
  };
}

/** What to say after a league is filled in (a size the pages can't take, no order set). */
export function wordsAfterFill(known: EspnKnown): string {
  const size = known.teams === null ? "" : sizeNote(known.teams);
  const noOrder = known.auction !== true && known.draftSlot === null;
  return `${size}${noOrder ? NO_ORDER : ""}`;
}

// ------------------------------------------------------- what changed on ESPN

const SEEN_KEY = "ontheclock.espn.seen.v1";

/** What ESPN itself last said of a league (only from a read that had the practice copy). */
interface Seen {
  readonly slot: number | null;
  readonly teams: number | null;
  readonly scoring: Scoring | null;
  readonly auction: boolean | null;
  readonly tePremium: number | null;
  readonly passTd: number | null;
  readonly budget: number | null;
  readonly lineup: string;
}

function seenMap(store: TextStore): Record<string, Seen> {
  try {
    const raw: unknown = JSON.parse(store.getItem(SEEN_KEY) ?? "{}");
    return typeof raw === "object" && raw !== null ? (raw as Record<string, Seen>) : {};
  } catch {
    return {};
  }
}

const lineupKey = (slots: Slots): string =>
  JSON.stringify(
    Object.entries(slots)
      .filter(([, n]) => (n ?? 0) > 0)
      .sort(),
  );

const seenOf = (known: EspnKnown): Seen => ({
  slot: known.draftSlot,
  teams: known.teams === null ? null : fitTeams(known.teams),
  scoring: known.scoring,
  auction: known.auction,
  tePremium: known.tePremium,
  passTd: known.passTd,
  budget: known.budget,
  lineup: lineupKey(known.slots),
});

/** Remember what ESPN said now, so a later change can be told from the person's own edit.
 * A read without the practice copy says nothing about those fields and is not kept. */
export function rememberSeen(store: TextStore, known: EspnKnown): void {
  if (!known.read) return;
  try {
    store.setItem(SEEN_KEY, JSON.stringify({ ...seenMap(store), [known.leagueId]: seenOf(known) }));
  } catch {
    // Private browsing or a full store: the next visit says nothing more.
  }
}

type Patch = { -readonly [K in keyof LeagueSetup]?: LeagueSetup[K] };

/** One field's comparison: ESPN's value now, ESPN's value last time (undefined: never
 * seen) and the page's. ESPN's value is taken when it differs from the page's and is
 * either new to us or moved since ESPN's last word (a typed value ESPN hasn't changed
 * since stays). */
const takes = <T>(now: T, was: T | undefined, here: T, seen: boolean): boolean =>
  now !== here && (!seen || was !== now);

interface Sync {
  readonly known: EspnKnown;
  readonly setup: LeagueSetup;
  readonly was: Seen | undefined;
  readonly patch: Patch;
  readonly lines: string[];
}

/** "was 5, now 10" when ESPN itself said something else before, else what the page had. */
function says(
  was: string | number | null | undefined,
  here: string | number,
  now: string | number,
  what: string,
): string {
  return was !== undefined && was !== null && was !== now
    ? `${what.charAt(0).toUpperCase()}${what.slice(1)} changed on ESPN: was ${was}, now ${now}.`
    : `ESPN has ${what}: ${now}. It was ${here} here.`;
}

function syncSpot(c: Sync): void {
  const { known, setup, was, patch, lines } = c;
  // The draft type the page ends up with (a snake draft typed over ESPN's auction stays).
  if (patch.auction ?? setup.auction) {
    if (setup.slot !== 0) patch.slot = 0;
    return;
  }
  const now = known.draftSlot;
  if (now !== null) {
    if (setup.slot === 0) {
      patch.slot = now;
      lines.push(`ESPN has your draft spot: ${now}.`);
    } else if (takes(now, was?.slot ?? undefined, setup.slot, was !== undefined)) {
      patch.slot = now;
      lines.push(says(was?.slot, setup.slot, now, "your draft spot"));
    }
  } else if (setup.slot !== 0 && setup.slot === was?.slot) {
    // Only ESPN's own spot loses its source; one typed over it stays.
    patch.slot = 0;
    lines.push("ESPN no longer has a draft order, so your draft spot isn't known now.");
  }
}

function syncSizeAndScoring(c: Sync): void {
  const { known, setup, was, patch, lines } = c;
  const seen = was !== undefined;
  const teams = known.teams === null ? null : fitTeams(known.teams);
  if (teams !== null && takes(teams, was?.teams ?? undefined, setup.teams, seen)) {
    patch.teams = teams;
    lines.push(says(was?.teams, setup.teams, teams, "your league's size"));
  }
  syncScoring(c);
}

function syncScoring(c: Sync): void {
  const { known, setup, was, patch, lines } = c;
  const seen = was !== undefined;
  if (known.scoring !== null) {
    if (!setup.scoringChecked) {
      // A league saved before its scoring was read: now it is, nothing to say.
      patch.scoring = known.scoring;
      patch.scoringChecked = true;
    } else if (takes(known.scoring, was?.scoring ?? undefined, setup.scoring, seen)) {
      patch.scoring = known.scoring;
      const before = was?.scoring ?? null;
      lines.push(
        before !== null && before !== known.scoring
          ? `Your league's scoring changed on ESPN: was ${scoringWords(before)}, now ${scoringWords(known.scoring)}.`
          : `ESPN has your scoring: ${scoringWords(known.scoring)}. It was ${scoringWords(setup.scoring)} here.`,
      );
    }
  } else if (setup.scoringChecked && (was?.scoring ?? null) !== null) {
    patch.scoringChecked = false;
    lines.push("ESPN's scoring now fits none of PPR, half PPR or standard: check it.");
  }
}

function syncDraftType(c: Sync): void {
  const { known, setup, was, patch, lines } = c;
  const seen = was !== undefined;
  if (
    known.auction !== null &&
    takes(known.auction, was?.auction ?? undefined, setup.auction, seen)
  ) {
    patch.auction = known.auction;
    const kind = known.auction ? "an auction" : "a snake draft";
    lines.push(
      (was?.auction ?? null) !== null && was?.auction !== known.auction
        ? `Your league's draft type changed on ESPN: it is ${kind}.`
        : `ESPN has this league as ${kind}.`,
    );
  }
}

function syncLineup(c: Sync): void {
  const { known, setup, was, patch, lines } = c;
  const seen = was !== undefined;
  if (Object.keys(known.slots).length > 0 && lineupKey(known.slots) !== lineupKey(setup.slots)) {
    if (!seen || was.lineup !== lineupKey(known.slots)) {
      patch.slots = known.slots;
      lines.push(
        seen ? "Your league's lineup changed on ESPN." : "Your lineup now matches ESPN's.",
      );
    }
  }
}

/** The tight end bonus, passing touchdown and budget: taken without a word. */
function syncQuiet(c: Sync): void {
  const { known, setup, was, patch } = c;
  const seen = was !== undefined;
  const quiet: [keyof Seen & keyof LeagueSetup, number | null][] = [
    ["tePremium", known.tePremium],
    ["passTd", known.passTd],
    ["budget", known.budget],
  ];
  for (const [field, now] of quiet) {
    if (
      now !== null &&
      takes(now, (was?.[field] ?? undefined) as number | undefined, setup[field], seen)
    ) {
      (patch as Record<string, unknown>)[field] = now;
    }
  }
}

/** What ESPN's read of this league changes on a page that already has it: the values to
 * take and a line for each that matters. Only a read that had the practice copy counts
 * (without it a missing value just means "not read"), and every field the fill-in sets is
 * compared, not three of them. */
export function syncWithEspn(
  store: TextStore,
  known: EspnKnown,
  setup: LeagueSetup,
): { readonly patch: Partial<LeagueSetup>; readonly lines: readonly string[] } {
  const c: Sync = { known, setup, was: seenMap(store)[known.leagueId], patch: {}, lines: [] };
  if (!known.read) return { patch: {}, lines: [] };
  syncDraftType(c);
  syncLineup(c);
  syncQuiet(c);
  syncSpot(c);
  syncSizeAndScoring(c);
  const name = (known.name ?? "").trim();
  if (setup.source.kind === "espn" && setup.source.name === undefined && name !== "") {
    c.patch.source = { kind: "espn", id: known.leagueId, name };
  }
  return { patch: c.patch, lines: c.lines };
}
