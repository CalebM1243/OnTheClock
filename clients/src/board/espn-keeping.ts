/** Who an ESPN keeper league has kept before its draft, from the list of the leagues the
 * extension read. */
import { keepingOf, type Keeping } from "../league/keeping";
import { loadEspnLeagues, oldReadText, type LeagueFetch } from "../league/load";

export interface Kept extends Keeping {
  /** Says that the read is an old one; "" for a fresh one. */
  readonly old?: string;
}

export async function espnKeeping(
  fetchFn: LeagueFetch,
  serverUrl: string,
  token: string,
  leagueId: string,
): Promise<Kept | null> {
  const got = await loadEspnLeagues(fetchFn, serverUrl, token);
  const league = got.kind === "ok" ? got.leagues.find((k) => k.leagueId === leagueId) : undefined;
  const keeping = keepingOf(league);
  if (league === undefined || keeping === null) return null;
  const marks = keeping.unset || keeping.kept.length > 0;
  return { ...keeping, old: marks ? oldReadText(league.readAt, Date.now()) : "" };
}
