/** The addresses of the League page's first answers, in one place: the page asks for them,
 * and so does the small script that asks before the page's code is here (site/early-start.ts).
 * Both must write the same address, or the answer would be fetched twice. */
import type { Platform, ServerRead } from "./choice";

const league = (platform: Platform, leagueId: string): string =>
  `/api/v1/${platform}/leagues/${encodeURIComponent(leagueId)}`;
const userQuery = (platform: Platform, username: string | null): string =>
  platform === "sleeper" && username !== null ? `?user=${encodeURIComponent(username)}` : "";

/** The ESPN leagues the extension sent. */
export const ESPN_LEAGUES = "/api/v1/espn/leagues";

export const lineupPath = (platform: Platform, leagueId: string, username: string | null): string =>
  `${league(platform, leagueId)}/lineup${userQuery(platform, username)}`;

/** Both lineups of this week's matchup, or of `team`'s. */
export function bothPath(
  platform: Platform,
  leagueId: string,
  username: string | null,
  team: string | null = null,
): string {
  const user = userQuery(platform, username);
  const other = team === null ? "" : `${user ? "&" : "?"}team=${encodeURIComponent(team)}`;
  return `${league(platform, leagueId)}/lineup/matchup${user}${other}`;
}

export const advicePath = (platform: Platform, leagueId: string, username: string | null): string =>
  `${league(platform, leagueId)}/waivers${userQuery(platform, username)}`;

/** A Sleeper (or Yahoo) league's kind and where it is in its year. */
export const formatPath = (leagueId: string, platform: ServerRead = "sleeper"): string =>
  `${league(platform, leagueId)}/format`;
