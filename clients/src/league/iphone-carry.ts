/**
 * The chosen league, carried into an iPhone's home-screen app (issue #1191, and
 * ../site/carry-cookie.ts for why). The page keeps it while it shows the steps to add the
 * app; the app reads it once, when it has no league of its own. The value is the text of
 * an alert's link (./deep-link), and only what that link's checks accept is ever written
 * or believed.
 */
import { CARRY_ATTRIBUTES, CARRY_COOKIE, dropCarry, type CookieJar } from "../site/carry-cookie";
import { chooseLinked, parseDeepLink, type DeepLink } from "./deep-link";
import { ESPN_CHOICE_KEY, loadChoice, loadYahooChoice, type Platform } from "./load";

const ONE_DAY_SECONDS = 86_400;
const MAX_TEXT = 100;

/** `text` as a whole league's link, or `null` for anything else. */
export function carried(text: string): DeepLink | null {
  if (text.length > MAX_TEXT) return null;
  const link = parseDeepLink(text);
  if (link === null || link.tab !== "lineup" || link.leagueId === null) return null;
  return text === linkText(link.platform, link.leagueId, link.username) ? link : null;
}

export function linkText(
  platform: Platform | null,
  leagueId: string,
  username: string | null,
): string | null {
  if (platform === "espn") return `lineup/espn/${leagueId}`;
  if (platform === "yahoo") return `lineup/yahoo/${leagueId}`;
  if (platform !== "sleeper" || username === null) return null;
  return `lineup/sleeper/${leagueId}/${username}`;
}

export function keepCarry(
  jar: CookieJar,
  platform: Platform,
  leagueId: string,
  username: string | null,
): void {
  const text = linkText(platform, leagueId, username);
  if (text === null || carried(text) === null) return;
  jar.cookie =
    `${CARRY_COOKIE}=${encodeURIComponent(text)}; ${CARRY_ATTRIBUTES}; ` +
    `Max-Age=${ONE_DAY_SECONDS}`;
}

function cookieValue(jar: CookieJar): string | null {
  const start = `${CARRY_COOKIE}=`;
  const found = jar.cookie.split("; ").find((part) => part.startsWith(start));
  return found === undefined ? null : found.slice(start.length);
}

function decoded(value: string): string {
  try {
    return decodeURIComponent(value);
  } catch {
    return "";
  }
}

/**
 * Opened from the home screen (`standalone`, which only iPhone and iPad say) with no
 * league saved: take the carried one as if it had been picked here, and delete the cookie.
 */
export function takeCarry(
  jar: CookieJar,
  store: { getItem(key: string): string | null; setItem(key: string, value: string): void },
  standalone: boolean | undefined,
): void {
  if (standalone !== true) return;
  if (
    loadChoice(store) !== null ||
    loadYahooChoice(store) !== null ||
    (store.getItem(ESPN_CHOICE_KEY) ?? "") !== ""
  )
    return;
  const value = cookieValue(jar);
  if (value === null) return;
  dropCarry(jar);
  const link = carried(decoded(value));
  if (link === null) return;
  try {
    chooseLinked(store, link);
  } catch {
    // Blocked or full storage: the page asks for the league, as it would anyway.
  }
}
