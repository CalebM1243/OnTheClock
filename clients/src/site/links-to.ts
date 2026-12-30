/** The links offered where a question comes up (#2535), in one place, so a page that
 * moves is changed once. */

/** Four weeks of defenses or kickers, on that position. */
export const defensesAhead = (position: "DEF" | "K"): string =>
  `/app/streamers/?position=${position}`;

/** Who should I start, with these players filled in (Sleeper's ids). */
export const compareMore = (ids: readonly string[]): string =>
  `/app/start/?players=${ids.map(encodeURIComponent).join(".")}`;

export const GAME_WEATHER = "/app/outlook/";
export const TRADE_CHART = "/app/trade-chart/";
export const HOST_DRAFT = "/app/host/";

/** The best possible draft. An ESPN league is named with its season; a Sleeper manager
 * picks the draft on the page. */
export const bestDraft = (espn?: { readonly leagueId: string; readonly season: number }): string =>
  espn === undefined
    ? "/app/hindsight/"
    : `/app/hindsight/?site=espn&draft=${encodeURIComponent(espn.leagueId)}&season=${espn.season}`;

export const PLAYING_TIME = "/app/roles/";

/** How long others were out with this injury, on his position. */
export const howLong = (part: string, position: string): string =>
  `/app/how-long-out/?part=${encodeURIComponent(part)}&position=${encodeURIComponent(position)}`;

export const TOUCHDOWN_LUCK = "/app/touchdowns/";
/** League's "What defenses give up". */
export const DEFENSES_GIVE = "/app/league/#allowed";

/** The list of what is left before the draft, on the Draft page (LeftToDo.tsx). */
export const READY_HREF = "/app/#get-ready";
/** The list's old home: the Board still answers there, and sends on to it (LeagueBar.tsx). */
export const BOARD_READY_HASH = "#get-ready";
/** The Board with its league form open at one field. */
export const boardFix = (at: string): string => `/app/board/#set-${at}`;
