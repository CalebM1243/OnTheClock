/**
 * Someone who chose their team from the league's list (issue #1707) may have no username we
 * can learn: their league is then opened with Sleeper's number for them, which Sleeper takes
 * wherever it takes a username. That number is never shown. Wherever a username is printed,
 * the team's name stands in its place.
 */
const KEY = "ontheclock.league.sleeper.teams.v1";

interface Store {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}

/** A Sleeper user id, not a name somebody chose. */
export const isSleeperId = (user: string): boolean => /^\d{15,25}$/.test(user.trim());

function teams(store: Pick<Store, "getItem">): Record<string, unknown> {
  try {
    const kept: unknown = JSON.parse(store.getItem(KEY) ?? "{}");
    return typeof kept === "object" && kept !== null ? (kept as Record<string, unknown>) : {};
  } catch {
    return {};
  }
}

export function rememberTeam(store: Store, user: string, team: string): void {
  if (!isSleeperId(user)) return;
  try {
    store.setItem(KEY, JSON.stringify({ ...teams(store), [user]: team }));
  } catch {
    // A full or blocked store: the pages show no name, and never the number.
  }
}

/** What to print for a username: itself, or the team's name for a number ("" if unknown). */
export function shownUser(store: Pick<Store, "getItem">, user: string): string {
  if (!isSleeperId(user)) return user;
  const team = teams(store)[user.trim()];
  return typeof team === "string" ? team : "";
}
