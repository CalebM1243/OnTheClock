/** The styles of every page under More, in one script: a page may use a class another
 * page's file defines, so they arrive together, in this order, with the first page opened
 * (more-loader.tsx). Each page's own code is still fetched alone (more-pages.ts). */
import { ALL_LEAGUE_CSS } from "./all-league.styles";
import { ALL_ROSTERS_CSS } from "./all-rosters.styles";
import { ALLOWED_CSS } from "./allowed.styles";
import { BRACKET_CSS } from "./bracket.styles";
import { SCRUB_CSS } from "./chart-scrub.styles";
import { DRAFT_CSS } from "./draft-styles";
import { HISTORY_CSS } from "./history.styles";
import { INJURY_CSS } from "./injury.styles";
import { HURT_CSS } from "./hurt.styles";
import { LUCK_CSS } from "./luck.styles";
import { NFL_GAME_CSS } from "./nfl-game.styles";
import { NFL_CSS } from "./nfl.styles";
import { ODDS_CSS } from "./odds.styles";
import { PLACES_CSS } from "./places.styles";
import { PLAYERS_CSS } from "./players.styles";
import { POWER_CSS } from "./power.styles";
import { PROFILES_CSS } from "./profiles.styles";
import { RECAP_CSS } from "./recap.styles";
import { REGRET_CSS } from "./regret.styles";
import { RIVALRIES_CSS } from "./rivalries.styles";
import { WORTH_CSS } from "./roster.styles";
import { LEAGUE_RULES_CSS } from "./rules.styles";
import { STANDINGS_CSS } from "./standings.styles";
import { STORY_CSS } from "./story.styles";
import { TRADES_CSS } from "./trades.styles";
import { TWO_TEAMS_CSS } from "./two-teams.styles";
import { WEEK_BY_WEEK_CSS } from "./week-by-week.styles";
import { WEEKS_AHEAD_CSS } from "./weeks-ahead.styles";
import { WHATIF_CSS } from "./whatif.styles";
import { WHO_CSS } from "./who.styles";
import { AWARDS_CSS } from "./awards.styles";
import { BUILT_CSS } from "./built.styles";
import { PRIZES_CSS } from "./prizes.styles";
import { CLAIMS_CSS } from "./claims.styles";
import { RECORDS_CSS } from "./records.styles";
import type { MoreId } from "./more-meta";

/** Each page's own, by the page (more-meta.ts), in the order they are joined. */
export const MORE_STYLES = {
  nfl: `${NFL_CSS}${NFL_GAME_CSS}`,
  allowed: ALLOWED_CSS,
  hurt: HURT_CSS,
  players: PLAYERS_CSS,
  who: WHO_CSS,
  rules: LEAGUE_RULES_CSS,
  rosters: ALL_ROSTERS_CSS,
  standings: STANDINGS_CSS,
  weekly: WEEK_BY_WEEK_CSS,
  weeks: WEEKS_AHEAD_CSS,
  odds: `${ODDS_CSS}${SCRUB_CSS}${BRACKET_CSS}${PLACES_CSS}`,
  power: POWER_CSS,
  luck: LUCK_CSS,
  injuries: INJURY_CSS,
  rivalries: RIVALRIES_CSS,
  history: HISTORY_CSS,
  records: RECORDS_CSS,
  claims: CLAIMS_CSS,
  built: BUILT_CSS,
  awards: AWARDS_CSS,
  prizes: PRIZES_CSS,
  story: STORY_CSS,
  moves: TRADES_CSS,
  whatif: WHATIF_CSS,
  regret: REGRET_CSS,
  recap: RECAP_CSS,
  stars: ALL_LEAGUE_CSS,
  managers: PROFILES_CSS,
  draft: DRAFT_CSS,
  compare: TWO_TEAMS_CSS,
  roster: WORTH_CSS,
} as const satisfies Record<MoreId, string>;

export const MORE_CSS = Object.values(MORE_STYLES).join("");
