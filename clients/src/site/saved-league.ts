/**
 * The league a browser has saved (the setup every prep page reads, what ESPN last said of
 * it, and the League page's own choices) belongs to whoever used the browser, not to a
 * server account. Everything of it is cleared in one place, when the person signs out and
 * when a different key replaces the saved one, so the next person starts clean.
 */
import type { TextStore } from "../dashboard/remembered";

/** Every local-storage key that holds league choices or settings. */
/** The League page's own league, noted in a tab's storage for a reload (league/page-league.ts). */
export const TAB_LEAGUE_KEY = "ontheclock.league.tab.v1";

export const SAVED_LEAGUE_KEYS: readonly string[] = [
  "ontheclock.setup.v1",
  "ontheclock.espn.seen.v1",
  "ontheclock.cheatsheet.v1",
  "ontheclock.keepers.format.v1",
  "ontheclock.keepers.sleeperUser.v1",
  "ontheclock.board.format.v1",
  "ontheclock.league.v1",
  "ontheclock.league.count.v1",
  "ontheclock.league.guillotine.v1",
  "ontheclock.league.espn.v1",
  "ontheclock.league.espn.seen.v1",
  "ontheclock.league.platform.v1",
  "ontheclock.league.alerts.v1",
  "ontheclock.league.odds-team.v1",
  "ontheclock.league.rivalry-team.v1",
  "ontheclock.keepers.extras.v1",
  "ontheclock.rewind.user.v1",
  "ontheclock.ready.v1",
  TAB_LEAGUE_KEY,
];

/** Forget that note in this tab. Never throws. */
export function dropTabLeague(): void {
  try {
    sessionStorage.removeItem(TAB_LEAGUE_KEY);
  } catch {
    // Blocked, or no browser: nothing was noted.
  }
}

type Clearable = TextStore & { removeItem?(key: string): void };

/** Forget the saved league. Never throws (blocked storage has nothing to forget). */
export function clearSavedLeague(store: TextStore): void {
  dropTabLeague();
  const target = store as Clearable;
  for (const key of SAVED_LEAGUE_KEYS) {
    try {
      if (target.removeItem === undefined) target.setItem(key, "");
      else target.removeItem(key);
    } catch {
      // Blocked or full storage: nothing was kept to forget.
    }
  }
}
