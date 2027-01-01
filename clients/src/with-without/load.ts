/** How a player did with and without a teammate (issue #2876), from the server. */
import type { PlayerSplits, TopSplits } from "../core/api.gen";
import { BAD_ANSWER } from "../core/words";
import { failure, LOAD_TIMEOUT_MS, request, type LeagueFetch, type Platform } from "../league/load";
import { loadSetup } from "../site/league-setup";

export interface SplitsPlace {
  readonly fetch: LeagueFetch;
  readonly serverUrl: string;
  readonly token: string;
  readonly platform: Platform;
  readonly storage: { getItem(key: string): string | null };
  /** `""`: no league; the prep pages' scoring is used. */
  readonly leagueId: string;
}

export const COULDNT = "This season's games couldn't be read.";

function scoringQuery(storage: SplitsPlace["storage"]): string {
  // Only read: nothing is saved from here.
  const store = { getItem: (key: string) => storage.getItem(key), setItem: () => undefined };
  const { scoring, passTd, tePremium } = loadSetup(store);
  return `scoring=${scoring}&passTd=${passTd}&tePremium=${tePremium}`;
}

export function splitsPath(place: SplitsPlace, playerId: string): string {
  const id = encodeURIComponent(playerId);
  if (place.leagueId === "") return `/api/v1/players/${id}/splits?${scoringQuery(place.storage)}`;
  const league = encodeURIComponent(place.leagueId);
  return `/api/v1/${place.platform}/leagues/${league}/players/${id}/splits`;
}

export const topPath = (storage: SplitsPlace["storage"]): string =>
  `/api/v1/nfl/splits?${scoringQuery(storage)}`;

export type Read<T> = { readonly found: T } | { readonly problem: string; readonly key?: boolean };

/** Never throws. `list` names the array every good answer has. */
async function read<T>(
  place: Pick<SplitsPlace, "fetch" | "serverUrl" | "token">,
  path: string,
  list: string,
): Promise<Read<T>> {
  const got = await request<Read<T>>(
    place.fetch,
    place.serverUrl,
    place.token,
    path,
    async (answer, sent) => {
      if (answer.status === 401) return { problem: COULDNT, key: true };
      if (answer.status !== 200) return failure(answer.status, sent, COULDNT);
      const body = (await answer.json()) as Record<string, unknown> | null;
      return Array.isArray(body?.[list]) ? { found: body as T } : { problem: BAD_ANSWER };
    },
    LOAD_TIMEOUT_MS,
  );
  if (!("kind" in got)) return got;
  return { problem: "message" in got ? got.message : COULDNT };
}

export const loadSplits = (place: SplitsPlace, playerId: string): Promise<Read<PlayerSplits>> =>
  read(place, splitsPath(place, playerId), "teammates");

export const loadTop = (place: SplitsPlace): Promise<Read<TopSplits>> =>
  read(place, topPath(place.storage), "rows");
