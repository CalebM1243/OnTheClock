/**
 * A tapped draft reminder for an ESPN league opens `/app/#draft/espn/{id}` (issue #1648): that
 * league is chosen, so the Draft page counts down to it. A link only chooses a league the
 * server lists for this person; else the page is as it was.
 */
import { loadEspnLeagues, type LeagueFetch } from "../league/load";
import { rememberEspn, rememberPlatform } from "../site/league-link";
import { loadRemembered, type TextStore } from "./remembered";

/** The part of `window` the link arrives through. */
export interface TappedPage {
  readonly location: {
    readonly hash: string;
    readonly pathname: string;
    readonly search: string;
    readonly origin: string;
  };
  readonly history: {
    readonly state: unknown;
    replaceState(data: unknown, unused: string, url: string): void;
  };
}

/** The page waits for the list, so a slow server may hold it up no longer than this. */
export const TAP_WAIT_MS = 4_000;

/** Choose the league the address names, and take the name out of the address. */
export async function followDraftTap(
  page: TappedPage,
  store: TextStore,
  fetchFn: LeagueFetch,
): Promise<void> {
  const { hash, pathname, search, origin } = page.location;
  const leagueId = /^#draft\/espn\/(\d{1,20})$/.exec(hash)?.[1];
  page.history.replaceState(page.history.state, "", pathname + search);
  if (leagueId === undefined) return;
  const got = await loadEspnLeagues(fetchFn, origin, loadRemembered(store).token, TAP_WAIT_MS);
  if (got.kind !== "ok" || !got.leagues.some((league) => league.leagueId === leagueId)) return;
  rememberPlatform(store, "espn");
  rememberEspn(store, leagueId);
}
