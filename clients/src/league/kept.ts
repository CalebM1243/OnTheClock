/**
 * What the League pages show in the first moment: this device's copy of the last good
 * lineup and waiver answers (last-answer.ts), until the new one arrives. The page says how
 * old it is the whole time (`Freshness`), and nothing kept is shown once it is a day old, is
 * about an earlier week, or belongs to another key or account.
 */
import type { LineupOut, WaiverAdvice } from "../core/api.gen";
import { loadRemembered, type TextStore } from "../dashboard/remembered";
import { accountMark, probeAccount } from "../site/account-probe";
import { keptEspnLeague } from "../site/espn-names";
import type { KeptAnswers } from "./keep-current";
import { forgetAnswer, keepAnswer, lastAnswer, type AnswerId } from "./last-answer";
import { looksLikeLineup, type LoadedLineup } from "./lineup-load";
import { looksLikeAdvice, type Loaded } from "./load";
import { loadChoice, seenMark, type Platform } from "./choice";
import { LINEUP_MAX_AGE_MS, sameGameWeek, stillGood } from "./stale-lineup";

/** Whose answers they are: `username` is the Sleeper one, `null` on ESPN. */
export interface Whose {
  readonly storage: TextStore;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly username: string | null;
}

/** What the answer is kept under, or `null` when it may not be kept. */
export function answerId(whose: Whose, what: string): AnswerId | null {
  // Nothing Yahoo said is kept in the browser: the privacy page promises it.
  if (whose.platform === "yahoo") return null;
  // A Google sign-in has no key here: until the server says whose session it is, nothing
  // kept is shown, so the next person on this browser never sees the last one's league.
  const who = whose.token !== "" ? seenMark(whose.token) : accountMark();
  if (who === null) return null;
  const { platform, leagueId: league, username } = whose;
  return { what, platform, league, username, who };
}

/** What a new answer is kept under, or `null` when the key it was read with has gone from this
 * device: signed out in another tab, whose answers a page left open must not put back. */
export function keepId(whose: Whose, what: string): AnswerId | null {
  if (whose.token !== "" && loadRemembered(whose.storage).token !== whose.token) return null;
  return answerId(whose, what);
}

/** Settles once the server has said whose session it is; `null` when that is known. */
export function ownerKnown(whose: Whose): Promise<unknown> | null {
  return whose.token !== "" || accountMark() !== null ? null : probeAccount();
}

/** A kept answer may be from before the server sent a field, which the types don't know:
 * what the server sent, or ``instead`` where it sent nothing. */
function sentOr<T>(value: T | undefined, instead: T): T {
  return value === undefined ? instead : value;
}

/** By list (``""``: the answer itself), the fields the page can't be drawn without. A list
 * an answer doesn't have is no matter; one of these missing, and the answer is not shown:
 * the page waits for the new one. */
type Needs = Readonly<Record<string, readonly string[]>>;
const PLAYER = ["playerId", "name"];
const OVER_ROSTER: Needs = {
  "overRoster.drop": PLAYER,
  "overRoster.ir": PLAYER,
  "overRoster.taxi": PLAYER,
};
const LINEUP_NEEDS: Needs = {
  "": ["team", "opponent", "opponentPoints", "pointsSet"],
  best: ["slot", "player"],
  changes: ["moves"],
  "changes.moves": ["slot", "player"],
  closeCalls: ["sit", "start", "moves"],
  "closeCalls.moves": ["slot", "player"],
  holes: ["slot", "fix", "player"],
  autoSubs: ["starter", "sub"],
  setSeats: ["player"],
  "around.games": ["first", "second"],
  ...OVER_ROSTER,
};
const ADVICE_NEEDS: Needs = {
  roster: PLAYER,
  moves: ["add", "drop", "gain"],
  streams: ["add", "drop", "current", "addPoints", "currentPoints"],
  irReturns: ["player", "drop"],
  alerts: ["player"],
  trending: ["player", "adds"],
  ...OVER_ROSTER,
};

type Entry = Readonly<Record<string, unknown>>;

/** Every object at ``path``, through the lists on the way. */
function at(body: unknown, path: string): Entry[] {
  const steps = path === "" ? [] : path.split(".");
  return steps.reduce<unknown[]>(
    (found, step) => found.flatMap((entry) => (entry as Entry | null)?.[step] ?? []),
    [body],
  ) as Entry[];
}

const holds = (body: object, needs: Needs): boolean =>
  Object.entries(needs).every(([path, fields]) =>
    at(body, path).every((entry) => fields.every((field) => entry[field] !== undefined)),
  );

const drawableLineup = (body: unknown): body is LineupOut =>
  looksLikeLineup(body) && holds(body, LINEUP_NEEDS);
const drawableAdvice = (body: unknown): body is WaiverAdvice =>
  looksLikeAdvice(body) && holds(body, ADVICE_NEEDS);

/** The waiver answer as it may still be shown, or `null` when it is from an earlier week.
 * A time to look again that has passed goes, and so does the news window: it was then. */
export function stillGoodAdvice(
  advice: WaiverAdvice,
  savedAt: number,
  now: number,
): WaiverAdvice | null {
  if (!sameGameWeek(savedAt, now)) return null;
  const passed = advice.lookAgain !== null && Date.parse(advice.lookAgain) <= now;
  return {
    ...advice,
    alerts: sentOr(advice.alerts, []),
    newsWindow: null,
    refreshSeconds: null,
    lookAgain: passed ? null : advice.lookAgain,
  };
}

/** The league's name, where this browser knows it, for the No signal screen (offline.js). */
function leagueName({ storage, platform, leagueId }: Whose): string | undefined {
  if (platform === "espn") return keptEspnLeague(storage, leagueId)?.name;
  const choice = loadChoice(storage);
  return choice?.leagueId === leagueId ? choice.name : undefined;
}

export function keptLineup(whose: Whose): KeptAnswers<LoadedLineup> {
  const { storage } = whose;
  return {
    known: () => ownerKnown(whose),
    find: (now) => {
      const id = answerId(whose, "lineup");
      const last = id && lastAnswer(storage, id, LINEUP_MAX_AGE_MS, now, drawableLineup);
      const sent = last && { ...last.body, upside: sentOr(last.body.upside, null) };
      const lineup = sent && stillGood(sent, last.savedAt, now);
      return lineup && last && { answer: { kind: "ok", lineup }, savedAt: last.savedAt };
    },
    keep: (answer, now) => {
      const id = keepId(whose, "lineup");
      if (id === null) return;
      if (answer.kind === "ok") keepAnswer(storage, id, answer.lineup, now, leagueName(whose));
      else if (answer.kind === "problem" && answer.gone === true) forgetAnswer(storage, id);
    },
  };
}

export function keptAdvice(whose: Whose): KeptAnswers<Loaded> {
  const { storage } = whose;
  return {
    known: () => ownerKnown(whose),
    find: (now) => {
      const id = answerId(whose, "waivers");
      const last = id && lastAnswer(storage, id, LINEUP_MAX_AGE_MS, now, drawableAdvice);
      const advice = last && stillGoodAdvice(last.body, last.savedAt, now);
      return advice && last && { answer: { kind: "ok", advice }, savedAt: last.savedAt };
    },
    keep: (answer, now) => {
      const id = keepId(whose, "waivers");
      if (id !== null && answer.kind === "ok") keepAnswer(storage, id, answer.advice, now);
    },
  };
}
