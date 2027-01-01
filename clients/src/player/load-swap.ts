/** What a free player would add to this team, asked for once his view knows that he is free.
 * Loaded with WouldHelp.tsx, so the prep pages' view stays as light as it was. */
import type { SwapAnswer, WaiverAdvice } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import { keptAdvice } from "../league/kept";
import { chosenLeague, LOAD_TIMEOUT_MS, loadAdvice, request } from "../league/load";
import { asking, type PlayerPlace } from "./load";

function looksLikeSwap(body: unknown): body is SwapAnswer {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return (
    typeof value.allowed === "boolean" &&
    typeof value.weeks === "number" &&
    (value.gain === null || typeof value.gain === "number") &&
    Array.isArray(value.reasons)
  );
}

/** The advice the Waivers page (or This week) last showed for this league, from this device:
 * null where neither was open lately. A move it lists must read the same in his view. */
export function shownAdvice(place: PlayerPlace, leagueId: string): WaiverAdvice | null {
  const { storage, token, platform } = place;
  const username = platform === "sleeper" ? nameOf(place) : null;
  // Only read here, and the League page's own store in full.
  const whose = { storage: storage as TextStore, token, platform, leagueId, username };
  const last = keptAdvice(whose).find(Date.now());
  return last?.answer.kind === "ok" ? last.answer.advice : null;
}

const nameOf = (place: PlayerPlace): string =>
  chosenLeague(place.storage, place.platform)?.username ?? "";

/** Pickups are switched off here: then nobody can be added on any day. Asked only of a player
 * who can't be added today, which is all that his own answer says. Not known counts as off. */
async function addsAreOff(place: PlayerPlace, leagueId: string): Promise<boolean> {
  const { fetch, serverUrl, token } = place;
  if (shownAdvice(place, leagueId) !== null) return false; // the caller has looked at it
  const got = await loadAdvice(fetch, serverUrl, token, leagueId, nameOf(place));
  return got.kind !== "ok" || got.advice.addsOff === true;
}

/** What adding a free player is worth to this team, priced as the Waivers page prices a move
 * (`GET /api/v1/{platform}/leagues/{league}/swap`). Null when there is no answer to show: the
 * view does without it, so why is not said. Never throws. */
export async function loadSwap(
  place: PlayerPlace,
  leagueId: string,
  playerId: string,
  timeoutMs = LOAD_TIMEOUT_MS,
  /** Who would go for him; left out: the page's own drop when the roster is full. */
  drop?: string,
): Promise<SwapAnswer | null> {
  const who = asking(place.platform, nameOf(place));
  const path =
    `/api/v1/${place.platform}/leagues/${encodeURIComponent(leagueId)}/swap` +
    `${who === "" ? "?" : `${who}&`}add=${encodeURIComponent(playerId)}` +
    (drop === undefined ? "" : `&drop=${encodeURIComponent(drop)}`);
  const got = await request<SwapAnswer | { readonly kind: "none" }>(
    place.fetch,
    place.serverUrl,
    place.token,
    path,
    async (answer) => {
      const body = answer.status === 200 ? await answer.json() : null;
      return looksLikeSwap(body) ? body : { kind: "none" };
    },
    timeoutMs,
  );
  if ("kind" in got) return null;
  const shut = place.platform === "sleeper" && got.addable === "no";
  return shut && (await addsAreOff(place, leagueId)) ? null : got;
}
