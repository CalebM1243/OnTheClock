/** Reads the lineup of a league that was only named on the League page. Its own file, so the
 * page loads it only when it is needed. */
import type { TextStore } from "../dashboard/remembered";
import { readLeague, type KeepersFetch } from "../keepers/load";
import { loadChoice, type LeagueFetch } from "../league/load";
import { loadKnownEspn } from "../site/espn-known";
import { loadSetup, sleeperFormat } from "../site/league-setup";
import { ownFormat, type OwnFormat } from "./league-format";
import type { DynastyFetch } from "./load";

/** The league's format, or `null` when its lineup can't be read. */
export async function readFormat(
  storage: TextStore,
  fetch: DynastyFetch,
  serverUrl: string,
  token: string,
): Promise<OwnFormat | null> {
  const { source } = loadSetup(storage);
  if (source.kind === "sleeper") {
    const choice = loadChoice(storage);
    if (choice?.leagueId !== source.id) return null;
    const read = await readLeague(
      fetch as KeepersFetch,
      serverUrl,
      token,
      source.id,
      choice.username,
      0,
    );
    return read.kind === "ok"
      ? ownFormat(sleeperFormat(read.value.league).slots, source.name)
      : null;
  }
  if (source.kind === "typed") return null;
  const known = await loadKnownEspn(fetch as LeagueFetch, serverUrl, token);
  const league = known.find((l) => l.leagueId === source.id);
  if (league === undefined || Object.keys(league.slots).length === 0) return null;
  return ownFormat(league.slots, league.name ?? source.name);
}
