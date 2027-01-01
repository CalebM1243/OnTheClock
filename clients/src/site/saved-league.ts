/**
 * The league a browser has saved (the setup every prep page reads, what ESPN last said of
 * it, and the League page's own choices) belongs to whoever used the browser, not to a
 * server account. Everything of it is cleared in one place, when the person signs out and
 * when a different key replaces the saved one, so the next person starts clean.
 */
import { clearJobs } from "./app-badge-clear";
import { dropKeptSheet } from "./drop-sheet";
import { LATELY_PAGES_KEY } from "./lately-pages";
import { ACCOUNT_MARK_KEY } from "./signed-in-note";
import type { TextStore } from "../dashboard/remembered";
import { dropCarry, type CookieJar } from "./carry-cookie";

/** Every local-storage key that holds league choices or settings. */
/** The League page's own league, noted in a tab's storage for a reload (league/page-league.ts). */
export const TAB_LEAGUE_KEY = "ontheclock.league.tab.v1";

/** Where this tab keeps the choices made on a page's lists (keep-choice.ts). */
export const CHOICES_KEY = "ontheclock.choices.v1";

export const SAVED_LEAGUE_KEYS: readonly string[] = [
  "ontheclock.setup.v1",
  // A preparation for each league (site/setups.ts).
  "ontheclock.setups.v1",
  // Players opened lately, shown in site search (site/lately.ts).
  "ontheclock.search.lately.v1",
  // And the list of names it searches (site/load-names.ts).
  "ontheclock.search.names.v1",
  // A draft hosted here (#2236): the names typed for its teams.
  "ontheclock.host.v1",
  "ontheclock.read.v1",
  "ontheclock.espn.seen.v1",
  "ontheclock.cheatsheet.v1",
  "ontheclock.moneyplan.v1",
  // What was ticked off the list for a draft you can't make (away/model.ts).
  "ontheclock.away.v1",
  "ontheclock.cheatsheet.mylist.v1",
  "ontheclock.keepers.format.v1",
  "ontheclock.keepers.sleeperUser.v1",
  "ontheclock.board.format.v1",
  "ontheclock.board.asked.v1",
  "ontheclock.asked.v1",
  "ontheclock.league.v1",
  "ontheclock.league.sleeperUser",
  "ontheclock.league.linked.v1",
  "ontheclock.league.count.v1",
  "ontheclock.league.drafts.v1",
  "ontheclock.league.guillotine.v1",
  // A trade on its way from the trade chart to the trade check (tradecheck/carry.ts).
  "ontheclock.trade.carry.v1",
  "ontheclock.league.nomoves.v1",
  // The tabs of a league whose season is over (league/after-tabs.ts).
  "ontheclock.league.row.v1",
  "ontheclock.league.rows.v1",
  "ontheclock.league.keep.v1",
  "ontheclock.league.espn.v1",
  "ontheclock.league.yahoo.v1",
  "ontheclock.league.espn.seen.v1",
  "ontheclock.league.espn.names.v1",
  "ontheclock.league.platform.v1",
  "ontheclock.league.alerts.v1",
  "ontheclock.league.kind.v1",
  "ontheclock.keepers.done.v1",
  "ontheclock.keepers.anyway.v1",
  "ontheclock.league.drafted.v1",
  // The newest day "This week in your league" has shown (league/LeagueNews.tsx).
  "ontheclock.leaguenews.seen.v1",
  "ontheclock.league.over.v1",
  "ontheclock.league.sleeper.teams.v1",
  "ontheclock.league.odds-team.v1",
  "ontheclock.league.picks.v1",
  "ontheclock.league.rivalry-team.v1",
  "ontheclock.league.chance.v1",
  "ontheclock.league.done.v1",
  "ontheclock.league.claims.v1",
  "ontheclock.league.last.v1",
  "ontheclock.league.order.v1",
  "ontheclock.keepers.extras.v1",
  "ontheclock.keepers.mine.v1",
  "ontheclock.rewind.user.v1",
  "ontheclock.ready.v1",
  "ontheclock.practice.last.v1",
  "ontheclock.practice.clock.v1",
  "ontheclock.practice.past.v1",
  "ontheclock.draft-record.v1",
  // Survivor picks: whose clubs have been used says who was here.
  "ontheclock.survivor.v1",
  "ontheclock.pick-notes.v1",
  "ontheclock.practice.v1",
  "ontheclock.practice.hand.v1",
  "ontheclock.practice.kept.v1",
  // Whose kept answers the No signal screen may show (signed-in-note.ts).
  ACCOUNT_MARK_KEY,
  TAB_LEAGUE_KEY,
  CHOICES_KEY,
];

/** The Sleeper name a stranger's leagues were found under on the front page (front/Peek.tsx).
 * Not one of the keys above: it alone doesn't make its browser a known visitor, who would
 * lose the front page. It is forgotten with them. */
export const FRONT_PEEK_KEY = "ontheclock.front.peek.v1";

/** The draft order draw's teams (order/keep.ts), which may be a league's. Forgotten like
 * the one above, and for the same reason not one of the keys above. */
export const DRAFT_ORDER_KEY = "ontheclock.draft-order.v1";

/** Keys with a league, a draft or a season in their name, or about one, that no list can hold:
 * the news and moves already seen (today/seen.ts, league/Lately.tsx), who is taken in a
 * playoff pool (playoffpool/taken.ts) and the draft a fold is open in (dashboard/NextPicks.tsx). */
export const SEEN_KEYS =
  /^(otc\.(news-seen|headlines-seen|lately\.seen)\.|ontheclock\.playoffpool\.|otc\.next-picks\.open$)/;

/** Changes each time a person is forgotten here (signing out, another key, a deleted account),
 * so a window that slept through it can tell. It says nothing about anyone. */
export const FORGOTTEN_KEY = "ontheclock.forgotten.v1";

/** Which forgetting was the last here; a page compares it with the one it opened after. */
export function lastForgotten(store: Pick<TextStore, "getItem">): string {
  try {
    return store.getItem(FORGOTTEN_KEY) ?? "";
  } catch {
    return ""; // blocked: nothing is kept, so nothing is forgotten
  }
}

/** Forget that note in this tab. Never throws. */
export function dropTabLeague(): void {
  try {
    sessionStorage.removeItem(TAB_LEAGUE_KEY);
  } catch {
    // Blocked, or no browser: nothing was noted.
  }
}

type Clearable = TextStore & { removeItem?(key: string): void; keys?(): readonly string[] };

/** Forget the saved league, and the copy of it kept for an iPhone's home-screen app.
 * Never throws (blocked storage has nothing to forget). */
export function clearSavedLeague(
  store: TextStore,
  jar: CookieJar | null = typeof document === "undefined" ? null : document,
): void {
  if (jar !== null) dropCarry(jar);
  dropTabLeague();
  try {
    sessionStorage.removeItem(CHOICES_KEY);
  } catch {
    // Blocked, or no browser: nothing was kept.
  }
  void dropKeptSheet(); // the cheat sheet kept for no signal is that person's too
  clearJobs(store); // and the number on the app's icon
  try {
    store.setItem(FORGOTTEN_KEY, String(Number(lastForgotten(store)) + 1));
  } catch {
    // Blocked or full storage: the other windows go by the key and the sign-in note.
  }
  const target = store as Clearable;
  const alone = [FRONT_PEEK_KEY, DRAFT_ORDER_KEY, LATELY_PAGES_KEY];
  const seen = target.keys?.().filter((key) => SEEN_KEYS.test(key)) ?? [];
  for (const key of [...SAVED_LEAGUE_KEYS, ...alone, ...seen]) {
    try {
      if (target.removeItem === undefined) target.setItem(key, "");
      else target.removeItem(key);
    } catch {
      // Blocked or full storage: nothing was kept to forget.
    }
  }
}
