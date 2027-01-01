/**
 * The address of the page on ESPN, Sleeper or Yahoo where a change is made. Built only from the
 * league id (never the username), and only for an id the page's own checks accept, so an
 * odd value in storage never turns into a link.
 *
 * Both sites use their team page. A page for adding players exists on each site, but its
 * address could not be confirmed from a public source, so none is guessed.
 */
import { leagueIdFromInput, type Platform } from "./load";

const ESPN_ID = /^\d{1,20}$/;

const NAMES: Record<Platform, string> = { sleeper: "Sleeper", espn: "ESPN", yahoo: "Yahoo" };
/** Our number for a Yahoo league: the season's game, then Yahoo's own number in nine digits. */
const YAHOO_ID = /^\d{1,4}(\d{9})$/;

/** The site's name, as the button says it. */
export const siteName = (platform: Platform): string => NAMES[platform];

/** The team page of the league on its site; `null` when the id is not one we accept. */
export function platformLink(platform: Platform, leagueId: string): string | null {
  if (platform === "espn") {
    return ESPN_ID.test(leagueId)
      ? `https://fantasy.espn.com/football/team?leagueId=${leagueId}`
      : null;
  }
  if (platform === "yahoo") {
    const own = YAHOO_ID.exec(leagueId)?.[1];
    return own === undefined || Number(own) === 0
      ? null
      : `https://football.fantasysports.yahoo.com/f1/${Number(own)}`;
  }
  return leagueIdFromInput(leagueId) === leagueId
    ? `https://sleeper.com/leagues/${leagueId}/team`
    : null;
}

/** The league's own front page, where its rules are reached from; `null` as
 * {@link platformLink}. Yahoo leagues have no rules page here, so none is built for them. */
export function leaguePage(platform: Platform, leagueId: string): string | null {
  if (platform === "yahoo" || platformLink(platform, leagueId) === null) return null;
  return platform === "espn"
    ? `https://fantasy.espn.com/football/league?leagueId=${leagueId}`
    : `https://sleeper.com/leagues/${leagueId}`;
}
