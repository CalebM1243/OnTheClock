/**
 * "Your league" as an answer in search needs it (issue #3109): with the settings the league
 * really has. A league that was only chosen on the League page is kept by name, its settings
 * unread, until a prep page reads them; here they are read for the answer, so "Gibbs or
 * Bijan?" in a half PPR league isn't answered with a full point a catch. Nothing is saved.
 */
import { readLeague } from "../keepers/ask";
import { loadYahooSetup } from "../league/load";
import { lastLeague, tokenOf, type AskPlace } from "./answer-parts";
import { loadKnownEspn, setupFromKnown } from "./espn-known";
import { loadSetupWithLeague } from "./league-link";
import { cleanSetup, setupFromSleeper, setupFromYahoo, type LeagueSetup } from "./league-setup";

/** What the league says of itself, or null when it can't be read. */
async function readFrom(setup: LeagueSetup, place: AskPlace): Promise<Partial<LeagueSetup> | null> {
  const { source } = setup;
  const { fetch, serverUrl } = place;
  const token = tokenOf(place);
  if (source.kind === "sleeper") {
    const league = lastLeague(place);
    if (league?.leagueId !== source.id || league.username === null) return null;
    const read = await readLeague(fetch, serverUrl, token, source.id, league.username, 0);
    if (read.kind !== "ok") return null;
    return setupFromSleeper(read.value.league, source.id, read.value.leagueName);
  }
  if (source.kind === "yahoo") {
    const read = await loadYahooSetup(fetch, serverUrl, token, source.id);
    return read.kind === "ok" ? setupFromYahoo(read.setup, source.id) : null;
  }
  if (source.kind === "typed") return null;
  const known = await loadKnownEspn(fetch, serverUrl, token);
  const league = known.find((one) => one.leagueId === source.id);
  return league === undefined ? null : setupFromKnown(league, setup);
}

export async function ownSetup(place: AskPlace): Promise<LeagueSetup> {
  const setup = loadSetupWithLeague(place.store);
  if (setup.source.kind === "typed" || setup.settingsRead) return setup;
  const read = await readFrom(setup, place).catch(() => null);
  return read === null ? setup : cleanSetup({ ...setup, settingsRead: true, ...read }, setup);
}

/** The league an answer's scoring is of; left out while it is only a guess. */
export function scoredFor({ source, settingsRead }: LeagueSetup): { readonly league?: string } {
  const name = source.kind === "typed" || !settingsRead ? undefined : source.name;
  return name === undefined ? {} : { league: name };
}
