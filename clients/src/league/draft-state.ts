/**
 * Where a league is in its year, for the Lineup, Waivers and Trades tabs: a league that
 * hasn't drafted has nothing for them to read, so they point at its draft instead.
 * Sleeper says so itself (`GET /api/v1/sleeper/leagues/{league}/format`); an ESPN
 * league is told from what the extension last sent. No browser globals here.
 */
import type { ServerRead } from "./choice";
import type { EspnLeagueKept } from "../core/api.gen";
import { kindIn, type Kind } from "../site/league-kind";
import { formatPath } from "./paths";
import type { Shape } from "../site/can-practice";
import { request, TOO_MANY, type LeagueFetch } from "./load";
import { playIn, type Play } from "./play";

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

/** This year's draft of a league whose teams already have players. */
export interface ComingDraft {
  /** Null: Sleeper names no draft. */
  readonly id: string | null;
  /** When it is set to start (epoch ms); null: no date, or it is on now. */
  readonly start: number | null;
  readonly onNow: boolean;
}

/** How a draft still to come is run, and the asked user's seat in it. */
export interface DraftOrder {
  readonly type: "snake" | "linear" | "auction";
  /** Null: the order isn't set, or the user has no seat in it. */
  readonly slot: number | null;
}

export interface SleeperLeagueRead {
  /** A draft still to come in a league that keeps its tabs. */
  readonly coming?: ComingDraft;
  readonly state: LeagueState;
  readonly name: string | null;
  /** The asked user's seat in the league's draft (only when `user` was given and the
   * order is set); `null` otherwise. */
  readonly draftSlot: number | null;
  /** How the league is played: as usual, guillotine or best ball. */
  readonly play?: Play;
  /** Whether its teams keep players, when the server says. */
  readonly leagueKind?: Kind;
  /** How many players a keeper league's teams keep, when the server lists them. */
  readonly kept?: number;
  /** Sleeper says the league is in season: it has drafted for good (not a dynasty league that
   * only has players before its rookie draft). */
  readonly inSeason?: true;
  /** The finished draft of a league that has drafted, when Sleeper names one. */
  readonly draftedId?: string;
  /** "drafted" only because rosters carried over: this year's draft is still to come. */
  readonly draftToCome?: boolean;
  /** The next four are read where the server says them. */
  readonly order?: DraftOrder;
  readonly teams?: number;
  readonly shape?: Shape;
}

/** Why a league could not be read, when the reason is something the person can act on:
 * not signed in (the server answered 401/403), the server couldn't be reached or is off,
 * or too many tries (429). Anything else is just "couldn't be read" (`null`). */
export interface LeagueProblem {
  readonly problem: "signin" | "offline" | "busy";
  /** The server-side words for `offline` and `busy`, as the League tabs already say them. */
  readonly message: string;
}

/** True for a league that was read (not a {@link LeagueProblem}). */
export function wasRead(got: SleeperLeagueRead | LeagueProblem | null): got is SleeperLeagueRead {
  return got !== null && "state" in got;
}

const DRAFT_ID = /^\d{1,25}$/;

/** A Sleeper league's state, with the reason when it can't be read and the person can act
 * on it. `null`: can't be read for any other reason (never throws). */
export async function loadSleeperLeague(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  leagueId: string,
  timeoutMs = STATE_TIMEOUT_MS,
  user: string | null = null,
  platform: ServerRead = "sleeper",
): Promise<SleeperLeagueRead | LeagueProblem | null> {
  const result = await request<{ kind: "ok"; read: SleeperLeagueRead | LeagueProblem | null }>(
    fetchFn,
    baseUrl,
    token,
    `${formatPath(leagueId, platform)}${user === null ? "" : `?user=${encodeURIComponent(user)}`}`,
    async (answer) => {
      if (answer.status === 401 || answer.status === 403) {
        return { kind: "ok", read: { problem: "signin", message: "" } };
      }
      if (answer.status === 429) {
        return { kind: "ok", read: { problem: "busy", message: TOO_MANY } };
      }
      if (answer.status !== 200) return { kind: "ok", read: null };
      return { kind: "ok", read: readState(await answer.json()) };
    },
    timeoutMs,
  );
  if ("read" in result) return result.read;
  // The server is off or couldn't be reached (`request` words both), not "your league".
  return result.kind === "problem" ? { problem: "offline", message: result.message } : null;
}

/** A Sleeper league's state; `null` when it can't be read (the tabs then do as before). */
export async function loadSleeperState(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  leagueId: string,
  timeoutMs = STATE_TIMEOUT_MS,
  user: string | null = null,
  platform: ServerRead = "sleeper",
): Promise<SleeperLeagueRead | null> {
  const got = await loadSleeperLeague(fetchFn, baseUrl, token, leagueId, timeoutMs, user, platform);
  return wasRead(got) ? got : null;
}

/** A seat in the draft order: a whole number from 1 to 64, else `null`. */
function seatOf(seat: unknown): number | null {
  return typeof seat === "number" && Number.isInteger(seat) && seat >= 1 && seat <= 64
    ? seat
    : null;
}

/** The draft still to come of a league whose teams have players. The draft's own state
 * counts, and nothing is said of one the server couldn't read. */
function comingDraft(value: Record<string, unknown>, id: string | null): ComingDraft | null {
  const draft = value.draftStatus;
  if (value.status === "drafting" || draft === "drafting" || draft === "paused") {
    return { id, start: null, onNow: true };
  }
  if (draft !== "pre_draft") return null;
  const start = typeof value.draftStart === "number" ? value.draftStart : null;
  return { id, start, onNow: false };
}

const finished = (draftId: string | null): Pick<SleeperLeagueRead, "draftedId"> =>
  draftId === null ? {} : { draftedId: draftId };

export function readState(body: unknown): SleeperLeagueRead | null {
  const read = stateOf(body);
  if (read === null) return null;
  const leagueKind = kindIn(body);
  const { kept } = body as { kept?: unknown };
  return {
    ...read,
    ...(leagueKind === null ? {} : { leagueKind }),
    ...(Array.isArray(kept) ? { kept: kept.length } : {}),
  };
}

function stateOf(body: unknown): SleeperLeagueRead | null {
  if (typeof body !== "object" || body === null) return null;
  const value = body as Record<string, unknown>;
  const name = typeof value.name === "string" && value.name !== "" ? value.name : null;
  const draftId =
    typeof value.draftId === "string" && DRAFT_ID.test(value.draftId) ? value.draftId : null;
  const draftSlot = seatOf(value.draftSlot);
  const play = playIn(value);
  switch (value.status) {
    case "pre_draft":
    case "drafting": {
      // A league that already has players (a dynasty league's rookie draft) keeps its tabs.
      if (value.hasPlayers === true) {
        const coming = comingDraft(value, draftId);
        return {
          state: { kind: "drafted" },
          name,
          draftSlot: null,
          play,
          draftToCome: true,
          ...(coming === null ? {} : { coming }),
        };
      }
      return {
        state: { kind: value.status === "drafting" ? "drafting" : "pre-draft", draftId },
        name,
        draftSlot,
        play,
      };
    }
    case "in_season":
      return {
        state: { kind: "drafted" },
        name,
        draftSlot: null,
        play,
        inSeason: true,
        ...finished(draftId),
      };
    case "complete":
      return { state: { kind: "over" }, name, draftSlot: null, play, ...finished(draftId) };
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
