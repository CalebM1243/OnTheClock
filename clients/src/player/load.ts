/** One player in one league, asked for when his view opens
 * (`GET /api/v1/{platform}/leagues/{league}/players/{player}`). Never throws. */
import type { PlayerView } from "../core/api.gen";
import { BAD_ANSWER } from "../core/words";
import { chosenEspnLeague } from "../league/espn-choice";
import {
  chosenLeague,
  ESPN_404,
  failure,
  loadEspnLeagues,
  LOAD_TIMEOUT_MS,
  request,
  type LeagueFetch,
  type Platform,
} from "../league/load";

export interface PlayerPlace {
  readonly serverUrl: string;
  readonly storage: { getItem(key: string): string | null };
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
}

export type LoadedPlayer =
  | { readonly kind: "ok"; readonly leagueId: string; readonly view: PlayerView }
  /** Not a failure, so nothing to try again: the league has no numbers for him. */
  | { readonly kind: "none"; readonly message: string }
  | { readonly kind: "problem"; readonly message: string };

const NOT_HIM = "This league's numbers don't have him.";
const NO_KEY = "Sign in to see his numbers in your league.";

function looksLikeView(body: unknown): body is PlayerView {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return typeof value.playerId === "string" && Array.isArray(value.games);
}

/** Who is asking, as a Sleeper league's address says it; the other sites know. */
export const asking = (platform: Platform, username: string): string =>
  platform === "sleeper" ? `?user=${encodeURIComponent(username)}` : "";

/** The league whose page he was opened from: its id and the way to ask for him. */
async function placeOf(place: PlayerPlace): Promise<{ id: string; query: string } | string> {
  if (place.platform !== "espn") {
    const choice = chosenLeague(place.storage, place.platform);
    if (choice === null) return NOT_HIM;
    return { id: choice.leagueId, query: asking(place.platform, choice.username) };
  }
  const chosen = chosenEspnLeague(place.storage);
  if (chosen !== null) return { id: chosen, query: "" };
  // Never chosen here: the pages show the first league of the list, so this does too.
  const listed = await loadEspnLeagues(place.fetch, place.serverUrl, place.token);
  if (listed.kind === "needs-key") return NO_KEY;
  if (listed.kind !== "ok") return listed.message;
  const first = listed.leagues[0];
  return first === undefined ? ESPN_404 : { id: first.leagueId, query: "" };
}

/** How long an answer read for the small card waits for the full view. */
const KEPT_MS = 60_000;
const kept = new Map<string, { readonly at: number; readonly loaded: LoadedPlayer }>();

/** `keep`: the answer is for the small card at the mouse, and opening him right after
 * shows it without asking again. */
export async function loadPlayer(
  place: PlayerPlace,
  playerId: string,
  timeoutMs = LOAD_TIMEOUT_MS,
  keep = false,
): Promise<LoadedPlayer> {
  const league = await placeOf(place);
  if (typeof league === "string") return { kind: "problem", message: league };
  const path =
    `/api/v1/${place.platform}/leagues/${encodeURIComponent(league.id)}` +
    `/players/${encodeURIComponent(playerId)}${league.query}`;
  const asked = `${place.token} ${path}`;
  const before = kept.get(asked);
  if (before !== undefined && Date.now() - before.at < KEPT_MS) return before.loaded;
  const got = await request<LoadedPlayer>(
    place.fetch,
    place.serverUrl,
    place.token,
    path,
    async (answer, sent) => {
      if (answer.status === 404) return { kind: "none", message: NOT_HIM };
      if (answer.status !== 200) return failure(answer.status, sent, NOT_HIM);
      const body = await answer.json();
      return looksLikeView(body)
        ? { kind: "ok", leagueId: league.id, view: body }
        : { kind: "problem", message: BAD_ANSWER };
    },
    timeoutMs,
  );
  if (got.kind === "needs-key") return { kind: "problem", message: NO_KEY };
  if (got.kind === "stale") return { kind: "none", message: got.message };
  if (keep && got.kind === "ok") kept.set(asked, { at: Date.now(), loaded: got });
  return got;
}
