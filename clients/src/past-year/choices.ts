/** What a draft of a past year is set up with, and the draft this tab was in the middle of. */
import { boardFormat, hasSavedLeague, loadSetup, type Scoring } from "../site/league-setup";
import type { TextStore } from "../dashboard/remembered";
import held from "../../../backend/src/ontheclock/seasons_past/last_season.json";

export const FIRST = 2015;
/** The one number the server reads too. */
export const LAST: number = held.lastSeason;
/** The last year there was for a draft kept before it said which. */
const FIRST_THROUGH = 2025;
/** Fantasy Football Calculator has no half-point list before. */
export const HALF_FROM = 2018;
export const SIZES = [8, 10, 12] as const;
export const YEARS: readonly number[] = Array.from(
  { length: LAST - FIRST + 1 },
  (_, i) => LAST - i,
);

export interface Choices {
  /** `null`: a surprise, told at the end. */
  readonly year: number | null;
  readonly scoring: Scoring;
  readonly teams: number;
  /** The draft spot; 0: drawn. */
  readonly seat: number;
}

/** The person's own league where it fits, else the usual league. */
export function firstChoices(storage: TextStore): Choices {
  const usual: Choices = { year: null, scoring: "ppr", teams: 12, seat: 0 };
  if (!hasSavedLeague(storage)) return usual;
  const setup = loadSetup(storage);
  const { scoring, teams } = boardFormat(setup);
  if (!SIZES.some((size) => size === teams)) return { ...usual, scoring };
  return { ...usual, scoring, teams, seat: setup.slot <= teams ? setup.slot : 0 };
}

/** `next` over `was`, made to fit: a spot that league has, a scoring that year has. */
export function choose(was: Choices, next: Partial<Choices>): Choices {
  const all = { ...was, ...next };
  const noHalf = all.year !== null && all.year < HALF_FROM && all.scoring === "half";
  return {
    ...all,
    scoring: noHalf ? "ppr" : all.scoring,
    seat: all.seat > all.teams ? 0 : all.seat,
  };
}

/** A draft or season under way, kept in this tab: a phone that reloads the page goes on. */
export interface Going {
  readonly choices: Choices;
  readonly seed: string;
  /** The last year there was when it began: a surprise is drawn from up to there. */
  readonly through: number;
  readonly picks: readonly number[];
  /** How many weeks have been seen; `null`: still drafting. */
  readonly weeks: number | null;
}

export const GOING_KEY = "ontheclock.past-year.v1";

type Tab = Pick<Storage, "getItem" | "setItem" | "removeItem">;

export function tabStore(): Tab | null {
  try {
    return typeof sessionStorage === "undefined" ? null : sessionStorage;
  } catch {
    return null; // blocked: the draft is only in the page
  }
}

const whole = (v: unknown, from: number, to: number): v is number =>
  Number.isInteger(v) && (v as number) >= from && (v as number) <= to;

function choicesIn(v: Partial<Choices> | undefined): Choices | null {
  if (v === undefined) return null;
  const { year, scoring, teams, seat } = v;
  if (year !== null && !whole(year, FIRST, LAST)) return null;
  if (scoring !== "ppr" && scoring !== "half" && scoring !== "std") return null;
  if (!SIZES.some((size) => size === teams) || !whole(teams, 8, 12)) return null;
  return whole(seat, 0, teams) ? { year, scoring, teams, seat } : null;
}

export function loadGoing(tab: Tab | null): Going | null {
  try {
    const kept = JSON.parse(tab?.getItem(GOING_KEY) ?? "null") as Partial<Going> | null;
    const choices = choicesIn(kept?.choices);
    if (kept === null || choices === null) return null;
    const { seed, picks, weeks } = kept;
    const through = whole(kept.through, FIRST, LAST) ? kept.through : FIRST_THROUGH;
    if (typeof seed !== "string" || !/^[a-z0-9]{8,32}$/.test(seed)) return null;
    if (!Array.isArray(picks) || !picks.every((p) => whole(p, 0, 400))) return null;
    return { choices, seed, through, picks, weeks: whole(weeks, 0, 17) ? weeks : null };
  } catch {
    return null;
  }
}

export function keepGoing(tab: Tab | null, going: Going | null): void {
  try {
    if (going === null) tab?.removeItem(GOING_KEY);
    else tab?.setItem(GOING_KEY, JSON.stringify(going));
  } catch {
    // Full or blocked: a reload starts over.
  }
}
