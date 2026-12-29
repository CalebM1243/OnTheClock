/** The sentences shown when something didn't load: ours, never the server's own trouble. */
import { UNREACHABLE } from "../core/words";

export const OUR_SIDE = "Something went wrong on our side. Try again in a minute.";
export const NO_CONNECTION = UNREACHABLE;

/** A server sentence that starts with the site it could not read from. */
const NAMED = /^(Sleeper|ESPN) (?:isn't answering|is unavailable)/;
/** The same, as the pages say it. */
const DOWN = /^(Sleeper|ESPN) isn't answering right now\. Try again in a minute\.$/;

/** The site a 503 says it couldn't read from, as a whole sentence; `null` when it says none. */
export function siteDown(status: number, detail: unknown): string | null {
  if (status !== 503 || typeof detail !== "string") return null;
  const site = NAMED.exec(detail)?.[1];
  return site === undefined ? null : `${site} isn't answering right now. Try again in a minute.`;
}

/** Whose fault a failed read was, from what it said: for the line over a kept answer. */
export function siteWhy(message: unknown): string | undefined {
  const site = typeof message === "string" ? DOWN.exec(message)?.[1] : undefined;
  return site === undefined ? undefined : `We can't reach ${site} right now.`;
}

/** Whether these words report a read that failed, not something that went well or a
 * sign-in that is needed. */
export const isFailure = (words: string): boolean =>
  words === NO_CONNECTION || /\(\d{3}\)$/.test(words) || siteWhy(words) !== undefined;

/** Yahoo didn't answer, or doesn't let us read yet: its fault as far as we know, so it is named. */
export const YAHOO_QUIET = "Yahoo isn't answering right now.";
export const YAHOO_DOWN = `${YAHOO_QUIET} Try again in a minute.`;

/** Words that show the text was not written for the person reading it. */
const INTERNAL = /internal server error|traceback|\.json\b|\.py\b|[\\/][\w.-]+[\\/]/i;

/** The sentence the server wrote for a refusal it chose to make ("your account was kept"),
 * or null where its text is not for people: it broke (500, 502, 504), or names its files. */
export function readableDetail(status: number, detail: unknown): string | null {
  if (status === 500 || status === 502 || status === 504) return null;
  if (typeof detail !== "string" || detail === "" || detail.length > 300) return null;
  return INTERNAL.test(detail) ? null : detail;
}

/** The server's two sentences while Yahoo has to be connected (`api/yahoo_season.py`). */
export const YAHOO_FIRST = "Connect your Yahoo account first.";

export const YAHOO_AGAIN = "Yahoo no longer lets us read your leagues. Connect Yahoo again.";

/** Where Yahoo is connected: the only thing that helps for either of them. */
export const YAHOO_CONNECT_PAGE = "/app/account/#yahoo";

export const needsYahoo = (message: string): boolean =>
  message === YAHOO_FIRST || message === YAHOO_AGAIN;
