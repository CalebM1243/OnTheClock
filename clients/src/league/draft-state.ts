/**
 * Where a league is in its year, for the Lineup, Waivers and Trades tabs: a league that
 * hasn't drafted has nothing for them to read, so they point at its draft instead.
 * Sleeper says so itself (`GET /api/v1/sleeper/leagues/{league}/format`); an ESPN
 * league is told from what the extension last sent. No browser globals here.
 */
import type { EspnLeagueKept } from "../core/api.gen";
import { request, type LeagueFetch } from "./load";

/** How long the tabs wait for the league's state: a slow or failing read must cost the
 * tab next to nothing, and then it loads as before. */
export const STATE_TIMEOUT_MS = 3_000;

export type LeagueState =
  /** Not drafted yet (`draftId` null: Sleeper names no draft, or an ESPN league). */
  | {
      readonly kind: "pre-draft";
      readonly draftId: string | null;
      /** An ESPN league: when it was last read (the draft may have happened since). */
      readonly readAt?: string;
    }
  | { readonly kind: "drafting"; readonly draftId: string | null }
  /** Drafted: the tabs work, or say that the season starts with week 1. */
  | { readonly kind: "drafted" }
  | { readonly kind: "over" };

export interface SleeperLeagueRead {
  readonly state: LeagueState;
  readonly name: string | null;
  /** The asked user's seat in the league's draft (only when `user` was given and the
   * order is set); `null` otherwise. */
  readonly draftSlot: number | null;
}

const DRAFT_ID = /^\d{1,25}$/;

/** A Sleeper league's state; `null` when it can't be read (the tabs then do as before). */
export async function loadSleeperState(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  leagueId: string,
  timeoutMs = STATE_TIMEOUT_MS,
  user: string | null = null,
  /** Called when the read failed for a reason asking again may fix: no answer, too many
   * tries, or a 5xx. A league that isn't there, or no sign-in, is not that. */
  onFail?: () => void,
): Promise<SleeperLeagueRead | null> {
  const result = await request<
    { kind: "ok"; read: SleeperLeagueRead | null } | { kind: "problem"; message: string }
  >(
    fetchFn,
    baseUrl,
    token,
    `/api/v1/sleeper/leagues/${encodeURIComponent(leagueId)}/format${
      user === null ? "" : `?user=${encodeURIComponent(user)}`
    }`,
    async (answer) => {
      if (answer.status === 429 || answer.status >= 500) return { kind: "problem", message: "" };
      if (answer.status !== 200) return { kind: "ok", read: null };
      return { kind: "ok", read: readState(await answer.json()) };
    },
    timeoutMs,
  );
  if (result.kind === "problem") onFail?.();
  return "read" in result ? result.read : null;
}

/** A seat in the draft order: a whole number from 1 to 64, else `null`. */
function seatOf(seat: unknown): number | null {
  return typeof seat === "number" && Number.isInteger(seat) && seat >= 1 && seat <= 64
    ? seat
    : null;
}

export function readState(body: unknown): SleeperLeagueRead | null {
  if (typeof body !== "object" || body === null) return null;
  const value = body as Record<string, unknown>;
  const name = typeof value.name === "string" && value.name !== "" ? value.name : null;
  const draftId =
    typeof value.draftId === "string" && DRAFT_ID.test(value.draftId) ? value.draftId : null;
  const draftSlot = seatOf(value.draftSlot);
  switch (value.status) {
    case "pre_draft":
    case "drafting": {
      // A league that already has players (a dynasty league's rookie draft) keeps its tabs.
      if (value.hasPlayers === true) return { state: { kind: "drafted" }, name, draftSlot: null };
      return {
        state: { kind: value.status === "drafting" ? "drafting" : "pre-draft", draftId },
        name,
        draftSlot,
      };
    }
    case "in_season":
      return { state: { kind: "drafted" }, name, draftSlot: null };
    case "complete":
      return { state: { kind: "over" }, name, draftSlot: null };
    default:
      return null; // not sent or odd: don't guess
  }
}

/** The state of the ESPN league shown, from what the extension last sent. `null` when
 * the kept data can't say whether it has drafted. */
export function espnState(kept: EspnLeagueKept | undefined): LeagueState | null {
  if (kept === undefined || kept.seasonOver) return null;
  if (kept.drafted === false) return { kind: "pre-draft", draftId: null, readAt: kept.readAt };
  return null;
}
