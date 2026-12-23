/**
 * What the extension remembers about the ESPN leagues it keeps up to date by itself
 * (`espn-background.ts`), and how the settings page shows it.
 *
 * Kept in `chrome.storage.local` (closed to web pages and content scripts by the worker
 * and the settings page). Per league exactly six facts and nothing else: the league's
 * number, its season, the person's team number, when it was last sent, when its history
 * was last sent, and why it stopped. Never the ESPN login (SWID or any cookie), and no
 * league or team name. At most {@link MAX_LEAGUES} leagues; the one visited longest ago
 * is dropped first (the list is kept in visit order, oldest first).
 */

export const LEAGUES_KEY = "espnBackgroundLeagues";
/** Absent counts as on. */
export const ENABLED_KEY = "espnBackgroundOn";
export const MAX_LEAGUES = 10;

/** When a season's data stops mattering: the 1st of March after it. */
export function seasonEnd(season: number): number {
  return Date.UTC(season + 1, 2, 1);
}

export interface RememberedLeague {
  readonly leagueId: string;
  readonly season: number;
  readonly teamId: number;
  /** Epoch ms of the last snapshot the server took (from a tab or from here). */
  readonly lastSentAt: number | null;
  /** Epoch ms of the last history, rivalries and past drafts the server took. */
  readonly lastHistoryAt: number | null;
  /** Why the league is not read any more, or null. A new visit clears it. */
  readonly problem: string | null;
}

/** Why a league stopped, when a visit to the league on ESPN ends it. */
export const AUTH_PROBLEM = "ESPN did not accept the login. Open the league on ESPN to resume.";
export const GONE_PROBLEM = "ESPN has no such league any more. Open the league on ESPN to resume.";
export const TEAM_PROBLEM =
  "Your team is not in this league any more. Open the league on ESPN to resume.";
export const STOPPED_BY_PERSON = "Stopped by you. Open the league on ESPN again to resume.";

const MAX_PROBLEM = 140;

function epoch(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) && value > 0 ? value : null;
}

/** The kept list, checked: anything that is not a league as described above is left out,
 * and no field but the six survives. */
export function readLeagues(raw: unknown): RememberedLeague[] {
  if (!Array.isArray(raw)) return [];
  const out: RememberedLeague[] = [];
  for (const item of raw) {
    if (typeof item !== "object" || item === null) continue;
    const v = item as Record<string, unknown>;
    if (typeof v.leagueId !== "string" || !/^\d{1,12}$/.test(v.leagueId)) continue;
    if (!Number.isInteger(v.season) || (v.season as number) < 2000 || (v.season as number) > 2100)
      continue;
    if (!Number.isInteger(v.teamId) || (v.teamId as number) < 0 || (v.teamId as number) > 1000)
      continue;
    if (out.some((entry) => entry.leagueId === v.leagueId)) continue;
    out.push({
      leagueId: v.leagueId,
      season: v.season as number,
      teamId: v.teamId as number,
      lastSentAt: epoch(v.lastSentAt),
      lastHistoryAt: epoch(v.lastHistoryAt),
      problem: typeof v.problem === "string" ? v.problem.slice(0, MAX_PROBLEM) : null,
    });
  }
  return out.slice(-MAX_LEAGUES);
}

/** `leagues` after a league page's waivers were sent at `now`: the league moves to the
 * end of the list (the newest visit) and the oldest is dropped past {@link MAX_LEAGUES}.
 * A season's history is not carried into the next season.
 *
 * Left as it is: a page of a season that is already over, or older than the one kept (a
 * look at last year's league must not replace this year's). A stop the person pressed
 * stays over the repeat sends of a page that is still open; only `newVisit` (the page's
 * first send after it loaded or moved to the league) ends it. Any other problem ends on
 * a send that worked. */
export function afterVisit(
  leagues: readonly RememberedLeague[],
  visit: { leagueId: string; season: number; teamId: number },
  now: number,
  newVisit = true,
): RememberedLeague[] {
  const before = leagues.find((entry) => entry.leagueId === visit.leagueId);
  if (now >= seasonEnd(visit.season)) return [...leagues];
  if (before !== undefined && visit.season < before.season) return [...leagues];
  const sameSeason = before !== undefined && before.season === visit.season;
  const stays = !newVisit && sameSeason && before.problem === STOPPED_BY_PERSON;
  const entry: RememberedLeague = {
    leagueId: visit.leagueId,
    season: visit.season,
    teamId: visit.teamId,
    lastSentAt: now,
    lastHistoryAt: sameSeason ? before.lastHistoryAt : null,
    problem: stays ? STOPPED_BY_PERSON : null,
  };
  return [...leagues.filter((e) => e.leagueId !== visit.leagueId), entry].slice(-MAX_LEAGUES);
}

/** `leagues` with one league's facts changed. */
export function withLeague(
  leagues: readonly RememberedLeague[],
  leagueId: string,
  change: Partial<Pick<RememberedLeague, "lastSentAt" | "lastHistoryAt" | "problem">>,
): RememberedLeague[] {
  return leagues.map((entry) => (entry.leagueId === leagueId ? { ...entry, ...change } : entry));
}

export interface LeagueRow {
  readonly leagueId: string;
  readonly text: string;
  readonly stopped: boolean;
}

/** "5 minutes ago" and so on, in plain words. */
export function ago(then: number | null, now: number): string {
  if (then === null) return "not yet";
  const minutes = Math.max(0, Math.round((now - then) / 60_000));
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} minute${minutes === 1 ? "" : "s"} ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 48) return `${hours} hour${hours === 1 ? "" : "s"} ago`;
  const days = Math.round(hours / 24);
  return `${days} days ago`;
}

/** The settings page's lines, one per league. */
export function leagueRows(leagues: readonly RememberedLeague[], now: number): LeagueRow[] {
  return [...leagues].reverse().map((entry) => ({
    leagueId: entry.leagueId,
    stopped: entry.problem !== null,
    text:
      `League ${entry.leagueId} (${entry.season} season): last sent ${ago(entry.lastSentAt, now)}` +
      (entry.problem === null ? "." : `. ${entry.problem}`),
  }));
}
