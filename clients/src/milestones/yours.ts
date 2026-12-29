/** The roster of the league this browser has chosen, to pick out "your players". Its own
 * file, loaded after the page: it brings the League page's reading code with it. */
import { loadRemembered, type TextStore } from "../dashboard/remembered";
import {
  chosenLeague,
  espnLeagueNow,
  loadAdvice,
  loadEspnAdvice,
  loadPlatform,
  loadYahooAdvice,
  type LeagueFetch,
  type Loaded,
} from "../league/load";
import { keyOf, type Yours } from "./yours-key";

function read(
  storage: TextStore,
  fetchFn: LeagueFetch,
  serverUrl: string,
  token: string,
): Promise<Loaded> | null {
  const platform = loadPlatform(storage);
  if (platform === "espn") {
    const league = espnLeagueNow(storage);
    return league === null ? null : loadEspnAdvice(fetchFn, serverUrl, token, league);
  }
  const chosen = chosenLeague(storage, platform);
  if (chosen === null) return null;
  return platform === "yahoo"
    ? loadYahooAdvice(fetchFn, serverUrl, token, chosen.leagueId)
    : loadAdvice(fetchFn, serverUrl, token, chosen.leagueId, chosen.username);
}

/** `null`: no league chosen here, or its roster can't be read (signed out, off season). */
export async function loadYours(
  storage: TextStore,
  fetchFn: LeagueFetch,
  serverUrl: string,
): Promise<Yours | null> {
  const found = await read(storage, fetchFn, serverUrl, loadRemembered(storage).token);
  if (found?.kind !== "ok") return null;
  return { keys: new Set(found.advice.roster.map(keyOf)) };
}
