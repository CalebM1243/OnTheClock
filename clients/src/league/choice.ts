/**
 * The league this browser has chosen, and what a league id and a Sleeper username look like.
 * Its own file, with no imports, so the small script that asks for a page's answers before
 * the page's code has arrived (site/early-start.ts) can read the choice too.
 */
const LEAGUE_ID = /^\d{6,25}$/;
const LEAGUE_IN_LINK = /\/leagues\/(\d{6,25})(?:[/?#]|$)/;
const USERNAME = /^[A-Za-z0-9_]{1,40}$/;

/** A Sleeper league id from a league link or the bare number; `null` otherwise. */
export function leagueIdFromInput(input: string): string | null {
  const text = input.trim();
  if (LEAGUE_ID.test(text)) return text;
  return LEAGUE_IN_LINK.exec(text)?.[1] ?? null;
}

export function validUsername(input: string): boolean {
  return USERNAME.test(input.trim());
}

/** The league and Sleeper username this browser used last. Its own storage key, apart
 * from the dashboard's settings, and only values that pass the same checks as typed. */
export interface LeagueChoice {
  readonly leagueId: string;
  readonly username: string;
  /** The league's name, when it came from the list (a choice saved before the list, or
   * from a pasted link, has none: it fills in the next time the list is read). */
  readonly name?: string;
}

/** The longest league name kept or shown; the server cuts the same. */
export const MAX_LEAGUE_NAME = 100;

const CHOICE_KEY = "ontheclock.league.v1";

export function loadChoice(store: { getItem(key: string): string | null }): LeagueChoice | null {
  let raw: unknown;
  try {
    raw = JSON.parse(store.getItem(CHOICE_KEY) ?? "null");
  } catch {
    return null;
  }
  if (typeof raw !== "object" || raw === null) return null;
  const value = raw as Record<string, unknown>;
  if (typeof value.leagueId !== "string" || typeof value.username !== "string") return null;
  const leagueId = leagueIdFromInput(value.leagueId);
  if (leagueId !== value.leagueId || !validUsername(value.username)) return null;
  const name = typeof value.name === "string" ? value.name.trim().slice(0, MAX_LEAGUE_NAME) : "";
  return name === ""
    ? { leagueId, username: value.username }
    : { leagueId, username: value.username, name };
}

export function saveChoice(
  store: { setItem(key: string, value: string): void },
  choice: LeagueChoice,
): void {
  store.setItem(CHOICE_KEY, JSON.stringify(choice));
}

export type Platform = "sleeper" | "espn";
/** The ESPN league picked last (the League and scouting pages share it). */
export const ESPN_CHOICE_KEY = "ontheclock.league.espn.v1";
const PLATFORM_KEY = "ontheclock.league.platform.v1";

export function loadPlatform(store: { getItem(key: string): string | null }): Platform {
  return store.getItem(PLATFORM_KEY) === "espn" ? "espn" : "sleeper";
}

export function savePlatform(
  store: { setItem(key: string, value: string): void },
  platform: Platform,
): void {
  store.setItem(PLATFORM_KEY, platform);
}

/** A short mark of an access key (not the key): the "seen" note belongs to one account,
 * so another account in the same browser never reads it. */
export function seenMark(token: string): string {
  let hash = 5381;
  for (let i = 0; i < token.length; i += 1) {
    hash = ((hash * 33) ^ token.charCodeAt(i)) >>> 0;
  }
  return hash.toString(36);
}
