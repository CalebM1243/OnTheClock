/**
 * The league a browser has saved (the setup every prep page reads, what ESPN last said of
 * it, and the League page's own choices) belongs to whoever used the browser, not to a
 * server account. Everything of it is cleared in one place, when the person signs out and
 * when a different key replaces the saved one, so the next person starts clean.
 */
import type { TextStore } from "../dashboard/remembered";
import { dropCarry, type CookieJar } from "./carry-cookie";

/** Every local-storage key that holds league choices or settings. */
export const SAVED_LEAGUE_KEYS: readonly string[] = [
  "ontheclock.setup.v1",
  "ontheclock.read.v1",
  "ontheclock.espn.seen.v1",
  "ontheclock.cheatsheet.v1",
  "ontheclock.keepers.format.v1",
  "ontheclock.keepers.sleeperUser.v1",
  "ontheclock.board.format.v1",
  "ontheclock.league.v1",
  "ontheclock.league.sleeperUser",
  "ontheclock.league.linked.v1",
  "ontheclock.league.count.v1",
  "ontheclock.league.drafts.v1",
  "ontheclock.league.guillotine.v1",
  "ontheclock.league.espn.v1",
  "ontheclock.league.espn.seen.v1",
  "ontheclock.league.espn.names.v1",
  "ontheclock.league.platform.v1",
  "ontheclock.league.alerts.v1",
  "ontheclock.league.kind.v1",
  "ontheclock.keepers.anyway.v1",
  "ontheclock.league.drafted.v1",
  "ontheclock.league.sleeper.teams.v1",
  "ontheclock.league.odds-team.v1",
  "ontheclock.league.rivalry-team.v1",
  "ontheclock.league.chance.v1",
  "ontheclock.league.done.v1",
  "ontheclock.league.last.v1",
  "ontheclock.keepers.extras.v1",
  "ontheclock.rewind.user.v1",
  "ontheclock.ready.v1",
  "ontheclock.practice.last.v1",
  "ontheclock.practice.past.v1",
  "ontheclock.practice.v1",
  "ontheclock.practice.hand.v1",
];

type Clearable = TextStore & { removeItem?(key: string): void };

/** Forget the saved league, and the copy of it kept for an iPhone's home-screen app.
 * Never throws (blocked storage has nothing to forget). */
export function clearSavedLeague(
  store: TextStore,
  jar: CookieJar | null = typeof document === "undefined" ? null : document,
): void {
  if (jar !== null) dropCarry(jar);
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
