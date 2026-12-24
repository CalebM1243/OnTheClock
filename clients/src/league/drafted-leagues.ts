/**
 * Sleeper leagues this browser has seen in season (issue #1073). A Sleeper league gets a new
 * id every season and never goes back to undrafted, so once `/format` has said "in season" the
 * tabs need not wait for it again: they show at once and ask beside it, as an ESPN league's do.
 * Only a league that really is in season is kept: never an unreadable answer, and never a
 * dynasty league that counts as drafted only because it has players (its rookie draft may be
 * ahead). The newest 20 ids; storage that is full or refused changes nothing else.
 */
const KEY = "ontheclock.league.drafted.v1";
const KEEP = 20;
const ID = /^\d{1,25}$/;

interface Store {
  getItem(key: string): string | null;
  setItem?(key: string, value: string): void;
}

function read(storage: Store): string[] {
  try {
    const parsed: unknown = JSON.parse(storage.getItem(KEY) ?? "[]");
    return Array.isArray(parsed)
      ? parsed.filter((id): id is string => typeof id === "string" && ID.test(id))
      : [];
  } catch {
    return [];
  }
}

/** Whether this browser has seen the league in season. */
export function isRememberedDrafted(storage: Store, leagueId: string | null): boolean {
  return leagueId !== null && read(storage).includes(leagueId);
}

/** Keeps the league as drafted (newest last, at most 20). */
export function rememberDrafted(storage: Store, leagueId: string): void {
  if (!ID.test(leagueId)) return;
  try {
    const rest = read(storage).filter((id) => id !== leagueId);
    storage.setItem?.(KEY, JSON.stringify([...rest, leagueId].slice(-KEEP)));
  } catch {
    // Nowhere to keep it: the tabs wait for the league's state, as before.
  }
}
