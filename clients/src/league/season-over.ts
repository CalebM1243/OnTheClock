/**
 * A finished league's pages (issue #961). The server answers Lineup, Waivers and Trades of
 * a league whose season ended with a 409 whose `detail` is a plain sentence ("This
 * league's season ended after week 17. The pages under More still work."). The pages show
 * that sentence as a normal notice instead of a text of their own. Every other 409 keeps
 * the page's own text.
 *
 * The start of the sentence is `season_over_text` in
 * `backend/src/ontheclock/waivers/season_end.py`; the backend test and clients/tests/espn-starts-once.test.tsx use the same sentence.
 */
import type { Answer } from "./load";

export const SEASON_OVER_START = "This league's season ended after week";
/** An ESPN look-back page before a week has been played (issue #1038): "This page starts
 * once week 1 has been played." Start of `starts_text` in
 * `backend/src/ontheclock/api/look_back.py`; the backend test and clients/tests/espn-starts-once.test.tsx use the same sentence. */
export const STARTS_START = "This page starts once week";
/** A league with its playoffs switched off (issue #1229): "This league has no playoffs, so
 * there are no playoff odds." Start of `NO_PLAYOFFS` in
 * `backend/src/ontheclock/playoffodds/service.py`. Calm notice, nothing to try again. */
export const NO_PLAYOFFS_START = "This league has no playoffs";
/** A guillotine league, or one played for total points: no odds and no rivalries, ever.
 * Start of `NO_MATCHUPS` in `backend/src/ontheclock/adapters/sleeper/weeks.py`. */
export const NO_MATCHUPS_START = "Teams in this league don't play each other";

const MAX_LENGTH = 200;

/** The server's season-over sentence in a 409's JSON, or `null` for any other answer. */
export function seasonOverSentence(json: unknown): string | null {
  return plainSentence(json, SEASON_OVER_START);
}

/** The server's "starts once week N has been played" sentence in a 409's JSON, or `null`. */
export function startsSentence(json: unknown): string | null {
  return plainSentence(json, STARTS_START);
}

/** A 409's JSON that only says nothing has been played yet. Server: the look-back pages'
 * services and `api/story.py`. */
const NOTHING_PLAYED =
  /^no (regular-season )?(week|game)( of this league)? has (been played|finished) yet\.?$/i;

/** What to say when a look-back page's 409 only means its league hasn't got going: the
 * "starts once week N" sentence, or `none` for a plain "nothing played yet". Any other 409:
 * `null`. */
export function beforeWeekOne(json: unknown, none: string): string | null {
  const starts = startsSentence(json);
  if (starts !== null) return starts;
  const detail = (json as { detail?: unknown } | null)?.detail;
  return typeof detail === "string" && NOTHING_PLAYED.test(detail) ? none : null;
}

/** The no-playoffs sentence in a 409's JSON, or `null` for any other answer. */
export function noPlayoffsSentence(json: unknown): string | null {
  return plainSentence(json, NO_PLAYOFFS_START);
}

/** The server's "teams don't play each other" sentence, or `null`. */
export function noMatchupsSentence(json: unknown): string | null {
  return plainSentence(json, NO_MATCHUPS_START);
}

/** The sentence for a league with two-week matchups, which has no playoff odds (issue #1293,
 * start of `TWO_WEEK_ODDS` in `api/playoff_odds.py`), or `null`. */
export function twoWeekOddsSentence(json: unknown): string | null {
  return plainSentence(json, "Playoff odds are not");
}

/** An ESPN league whose matchups last two weeks has no Week recap (start of
 * `TWO_WEEK_RECAP` in `backend/src/ontheclock/api/story.py`). */
export function noRecapSentence(json: unknown): string | null {
  return plainSentence(json, "The recap covers one week");
}

function plainSentence(json: unknown, start: string): string | null {
  const detail = (json as { detail?: unknown } | null)?.detail;
  if (typeof detail !== "string" || !detail.startsWith(start)) return null;
  // Plain text only, and never more than a short sentence or two.
  let clean = "";
  for (let i = 0; i < detail.length; i++) {
    const code = detail.charCodeAt(i);
    clean += code < 32 || code === 127 ? " " : detail.charAt(i);
  }
  clean = clean.trim();
  return clean.length > MAX_LENGTH ? `${clean.slice(0, MAX_LENGTH - 1)}…` : clean;
}

/** The sentence of a 409 answer; `null` if it is some other 409 or can't be read. */
export async function seasonOverOf(answer: Answer): Promise<string | null> {
  if (answer.status !== 409) return null;
  try {
    return seasonOverSentence(await answer.json());
  } catch {
    return null;
  }
}

/** The "starts once week N has been played" sentence of a 409 answer; `null` for any
 * other answer. Its pages show it as a calm notice with nothing to try again. */
export async function startsOnceOf(answer: Answer): Promise<string | null> {
  if (answer.status !== 409) return null;
  try {
    return startsSentence(await answer.json());
  } catch {
    return null;
  }
}
