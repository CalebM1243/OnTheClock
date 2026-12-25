/** Who a keeper league has kept before its draft: Sleeper says so of the league, and for
 * ESPN it comes with the list of the leagues the extension read. Loaded apart from the page. */
import { keepingOf, type Keeping } from "../league/keeping";
import { loadEspnLeagues, oldReadText, type LeagueFetch } from "../league/load";
import { kindIn, rememberKind, type Kind } from "../site/league-kind";
import type { TextStore } from "../dashboard/remembered";
import { call, LOAD_TIMEOUT_MS, type BoardFetch, type Result } from "./load";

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

/** What a Sleeper league says of the players its teams keep. */
export interface LeagueKeeps {
  readonly kind: Kind | null;
  /** Who is kept, before a keeper league's draft; `null` for any other league. */
  readonly keeping: Keeping | null;
}

const keepsOf = (body: unknown): LeagueKeeps => ({
  kind: kindIn(body),
  keeping: keepingOf(body),
});

export function loadKeeping(
  fetchFn: BoardFetch,
  baseUrl: string,
  token: string,
  leagueId: string,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<Result<LeagueKeeps>> {
  return call(
    fetchFn,
    baseUrl,
    token,
    `/api/v1/sleeper/leagues/${encodeURIComponent(leagueId)}/format`,
    {},
    keepsOf,
    timeoutMs,
  );
}

/** The chosen Sleeper league's kept players, its kind remembered; `null` on a failed read. */
export async function sleeperKeeping(
  fetchFn: BoardFetch,
  serverUrl: string,
  token: string,
  leagueId: string,
  storage: TextStore,
  stillWanted: () => boolean,
): Promise<Keeping | null> {
  const got = await loadKeeping(fetchFn, serverUrl, token, leagueId);
  if (!stillWanted() || got.kind !== "ok") return null;
  if (got.value.kind !== null) rememberKind(storage, leagueId, got.value.kind);
  return got.value.keeping;
}
