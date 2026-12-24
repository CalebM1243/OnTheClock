/**
 * The address of the page on ESPN or Sleeper where a change is made. Built only from the
 * league id (never the username), and only for an id the page's own checks accept, so an
 * odd value in storage never turns into a link.
 *
 * Both sites use their team page. A page for adding players exists on each site, but its
 * address could not be confirmed from a public source, so none is guessed.
 */
import { leagueIdFromInput, type Platform } from "./load";

const ESPN_ID = /^\d{1,20}$/;

/** The site's name, as the button says it. */
export const siteName = (platform: Platform): string => (platform === "espn" ? "ESPN" : "Sleeper");

/** The team page of the league on its site; `null` when the id is not one we accept. */
export function platformLink(platform: Platform, leagueId: string): string | null {
  if (platform === "espn") {
    return ESPN_ID.test(leagueId)
      ? `https://fantasy.espn.com/football/team?leagueId=${leagueId}`
      : null;
  }
  return leagueIdFromInput(leagueId) === leagueId
    ? `https://sleeper.com/leagues/${leagueId}/team`
    : null;
}
