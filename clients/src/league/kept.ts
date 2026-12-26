/**
 * What the League pages show in the first moment: this device's copy of the last good
 * lineup and waiver answers (last-answer.ts), until the new one arrives. The page says how
 * old it is the whole time (`Freshness`), and nothing kept is shown once it is a day old, is
 * about an earlier week, or belongs to another key or account.
 */
import type { WaiverAdvice } from "../core/api.gen";
import { loadRemembered, type TextStore } from "../dashboard/remembered";
import { accountMark, probeAccount } from "../site/account-probe";
import type { KeptAnswers } from "./keep-current";
import { forgetAnswer, keepAnswer, lastAnswer, type AnswerId } from "./last-answer";
import { looksLikeLineup, type LoadedLineup } from "./lineup-load";
import { looksLikeAdvice, type Loaded } from "./load";
import { seenMark, type Platform } from "./choice";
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
    newsWindow: null,
    refreshSeconds: null,
    lookAgain: passed ? null : advice.lookAgain,
  };
}

export function keptLineup(whose: Whose): KeptAnswers<LoadedLineup> {
  const { storage } = whose;
  return {
    known: () => ownerKnown(whose),
    find: (now) => {
      const id = answerId(whose, "lineup");
      const last = id && lastAnswer(storage, id, LINEUP_MAX_AGE_MS, now, looksLikeLineup);
      const lineup = last && stillGood(last.body, last.savedAt, now);
      return lineup && last && { answer: { kind: "ok", lineup }, savedAt: last.savedAt };
    },
    keep: (answer, now) => {
      const id = keepId(whose, "lineup");
      if (id === null) return;
      if (answer.kind === "ok") keepAnswer(storage, id, answer.lineup, now);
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
      const last = id && lastAnswer(storage, id, LINEUP_MAX_AGE_MS, now, looksLikeAdvice);
      const advice = last && stillGoodAdvice(last.body, last.savedAt, now);
      return advice && last && { answer: { kind: "ok", advice }, savedAt: last.savedAt };
    },
    keep: (answer, now) => {
      const id = keepId(whose, "waivers");
      if (id !== null && answer.kind === "ok") keepAnswer(storage, id, answer.advice, now);
    },
  };
}
