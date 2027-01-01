/**
 * Talking to the practice routes (`/api/v1/practice`). No browser globals here: the
 * page passes its own `fetch`. Every call answers, never throws, and gives up after
 * `timeoutMs`.
 */
import type { Slots } from "../cheatsheet/settings";
import { readableDetail } from "../site/problem-words";
import { ask, unanswered } from "../core/ask";
import { SERVER_OFF } from "../core/host-answer";
import type {
  EspnPracticeLeague,
  PracticePlayer,
  PracticeState,
  PracticeEntry,
  PracticeKept,
  PracticeTeam,
  RecentPickOut,
} from "../core/api.gen";
import { checkServerUrl } from "../core/server-url";
import { leagueIdFromInput } from "../league/load";
import { BUSY, NEEDS_HTTPS, UNREACHABLE, errorText } from "../core/words";

export { leagueIdFromInput };

export type PracticeFetch = (
  url: string,
  init: {
    method?: string;
    headers: Record<string, string>;
    body?: string;
    signal?: AbortSignal;
    credentials?: "same-origin";
  },
) => Promise<{ status: number; json(): Promise<unknown> }>;

export interface PracticeSettings {
  readonly teams: number;
  readonly lineup: "1qb" | "sf" | "2qb";
  readonly scoring: "ppr" | "half" | "std";
  readonly bench: number;
  readonly flex: number;
  readonly kicker: boolean;
  readonly tePremium: number;
  /** Points for a passing touchdown (4 when not sent). */
  readonly passTd?: 4 | 6;
  /** The league's own lineup and bench; with it, lineup, flex, bench and kicker say nothing. */
  readonly slots?: Slots;
  /** null: drawn at random. */
  readonly slot: number | null;
  readonly sleeperLeague?: string;
  readonly team?: string;
  /** With sleeperLeague: leave the league's kept players in the draft. */
  readonly withoutKept?: boolean;
  /** With a league: kept players typed in over its own list. */
  readonly kept?: readonly {
    readonly player: string;
    readonly team: string | null;
    readonly round: number | null;
  }[];
  /** An ESPN league the extension sent from a league page. */
  readonly espnLeague?: string;
  /** Without a league (a league's own draft says which). */
  readonly draftType: "snake" | "auction";
  /** In an auction: every team's money. */
  readonly budget: number;
  /** The first round the person picks in (1 when not sent); the ones before are picked
   * for them. */
  readonly startRound?: 4 | 7 | 10;
  /** With startRound: "My plan" picks before it; the advice when not sent. */
  readonly early?: "plan";
  /** "byHand": no computer teams; the person enters every team's pick. */
  readonly mode?: "practice" | "byHand";
  /** With "byHand": players already picked, in order (to start again from). */
  readonly picks?: readonly string[];
  /** With "byHand" in an auction: sales already made, in order (to start again from). */
  readonly sales?: readonly HandSale[];
}

/** A player, the team that won him (its number) and the price. */
export interface HandSale {
  readonly player: string;
  readonly slot: number;
  readonly price: number;
}

export const DEFAULT_SETTINGS: PracticeSettings = {
  teams: 12,
  lineup: "1qb",
  scoring: "ppr",
  bench: 6,
  flex: 1,
  kicker: true,
  tePremium: 0,
  slot: null,
  draftType: "snake",
  budget: 200,
};

/** The server's own shapes (generated from its OpenAPI document). */
export type { PracticePlayer, PracticeState } from "../core/api.gen";
export type PracticePick = RecentPickOut;
export type Team = PracticeTeam;
export type KeptPlayer = PracticeKept;
export type EspnLeague = EspnPracticeLeague;

export type Answer<T> =
  | { readonly ok: true; readonly value: T }
  /* `code`: the server's short name for a refusal a page acts on (#1618). */
  | {
      readonly ok: false;
      readonly status: number;
      readonly message: string;
      readonly code?: string;
    };

export const TIMEOUT_MS = 45_000;
const PRACTICE = "/api/v1/practice";

/** What the server's answer `status` means for the person. */
export function problemFor(status: number, sent: string | null): string {
  const detail = readableDetail(status, sent);
  if (status === 401 || status === 403) {
    return "Sign in to start your practice draft.";
  }
  if (status === 404) return "That practice draft has ended. Start a new one.";
  if (status === 429 || status === 503) {
    return detail ?? BUSY;
  }
  return detail ?? errorText(status);
}

async function saidIn(answer: {
  json(): Promise<unknown>;
}): Promise<{ readonly detail: string | null; readonly code?: string }> {
  try {
    const body = (await answer.json()) as { detail?: unknown; code?: unknown };
    const detail = typeof body.detail === "string" ? body.detail : null;
    return typeof body.code === "string" ? { detail, code: body.code } : { detail };
  } catch {
    return { detail: null };
  }
}

export interface Client {
  readonly fetch: PracticeFetch;
  readonly baseUrl: string;
  readonly token: string;
  readonly timeoutMs?: number;
}

/** One request to the practice routes. */
export async function call<T>(
  client: Client,
  path: string,
  method: "GET" | "POST" | "PUT" | "DELETE" = "GET",
  body?: unknown,
): Promise<Answer<T>> {
  // Without a safe address nothing is sent at all.
  if (!checkServerUrl(client.baseUrl).ok) return { ok: false, status: 0, message: NEEDS_HTTPS };
  const got = await ask(
    client.fetch,
    client.baseUrl,
    client.token,
    `${PRACTICE}${path}`,
    { method, ...(body === undefined ? {} : { body: JSON.stringify(body) }) },
    client.timeoutMs ?? TIMEOUT_MS,
    async (answer): Promise<Answer<T>> => {
      if (answer.status >= 200 && answer.status < 300) {
        const value = answer.status === 204 ? null : await answer.json();
        return { ok: true, value: value as T };
      }
      const { detail, code } = await saidIn(answer);
      return {
        ok: false,
        status: answer.status,
        message: problemFor(answer.status, detail),
        ...(code === undefined ? {} : { code }),
      };
    },
  );
  if (!unanswered(got)) return got;
  // Status 503, not the host's 404: the page reads a 404 as "this draft is gone" (and
  // lets a by-hand board go), and a 503 is asked again by itself.
  return got.noAnswer === "off"
    ? { ok: false, status: 503, message: SERVER_OFF }
    : { ok: false, status: 0, message: UNREACHABLE };
}

export function startPractice(
  client: Client,
  settings: PracticeSettings,
): Promise<Answer<PracticeState>> {
  return call<PracticeState>(client, "", "POST", settings);
}

/** The round being picked for the draft being started; null when none is, or unknown. */
export async function fillingRound(client: Client): Promise<number | null> {
  const answer = await call<{ round: number | null }>(client, "/filling");
  return answer.ok ? (answer.value.round ?? null) : null;
}

/** Goes on by hand from a draft the server is following: the board it has, no pick typed
 * again. ``from`` is a Sleeper draft id or an ESPN feed id. */
export async function startFromDraft(
  client: Client,
  from: string,
  slot: number,
): Promise<Answer<PracticeState>> {
  const answer = await call<PracticeState>(client, "/from-draft", "POST", { draftId: from, slot });
  // A 404 here is the followed draft, not a practice draft: say so.
  return !answer.ok && answer.status === 404
    ? {
        ...answer,
        message:
          "We aren't following that draft any more (or it belongs to another account). Open the draft panel on it, then try again.",
      }
    : answer;
}

/** The draft and team a link asks to go on by hand from (`?from=…&slot=…`), if it is a
 * well-formed ask. */
export function carryOverAsk(search: string): { from: string; slot: number } | null {
  const query = new URLSearchParams(search);
  const from = query.get("from") ?? "";
  const slot = Number(query.get("slot"));
  if (!/^(\d{1,25}|espn-[0-9a-f]{32})$/.test(from)) return null;
  return Number.isInteger(slot) && slot >= 1 && slot <= 64 ? { from, slot } : null;
}

/** A Sleeper league's teams. */
export async function leagueTeams(
  client: Client,
  leagueId: string,
): Promise<Answer<readonly Team[]>> {
  const answer = await leagueRead(client, leagueId);
  return answer.ok ? { ok: true, value: answer.value.teams } : answer;
}

/** A Sleeper league's teams and how many starting spots take individual defenders (0:
 * none, or a server from before the count). */
export async function leagueRead(
  client: Client,
  leagueId: string,
): Promise<
  Answer<{
    readonly teams: readonly Team[];
    readonly defenders: number;
    /** The kept players a practice draft would start with. */
    readonly kept: readonly KeptPlayer[];
    readonly rounds: number;
    /** A keeper league: kept players can be typed in. */
    readonly keeperLeague: boolean;
    /** The league's own time for a pick; null: not known, or no limit. */
    readonly pickSeconds: number | null;
  }>
> {
  const answer = await call<{
    teams: Team[];
    defenders?: number;
    kept?: KeptPlayer[];
    rounds?: number;
    keeperLeague?: boolean;
    pickSeconds?: number | null;
  }>(client, `/leagues/${encodeURIComponent(leagueId)}`);
  if (!answer.ok) return answer;
  const { teams, defenders, kept, rounds, keeperLeague, pickSeconds } = answer.value;
  return {
    ok: true,
    value: {
      teams,
      defenders: typeof defenders === "number" ? defenders : 0,
      // A server from before the list says nothing of them.
      kept: Array.isArray(kept) ? kept : [],
      rounds: typeof rounds === "number" ? rounds : 0,
      keeperLeague: keeperLeague === true,
      pickSeconds: pickSeconds ?? null,
    },
  };
}

export function practiceState(client: Client, draftId: string): Promise<Answer<PracticeState>> {
  return call<PracticeState>(client, `/${encodeURIComponent(draftId)}`);
}

export async function playersLeft(
  client: Client,
  draftId: string,
  query: string,
  position: string | null,
  limit = 80,
): Promise<Answer<readonly PracticePlayer[]> & { readonly picksFrom?: "ffc" }> {
  const params = new URLSearchParams({ limit: String(limit) });
  if (query.trim() !== "") params.set("q", query.trim().slice(0, 40));
  if (position !== null) params.set("position", position);
  const answer = await call<{ players: PracticePlayer[]; picksFrom?: string }>(
    client,
    `/${encodeURIComponent(draftId)}/players?${params}`,
  );
  if (!answer.ok) return answer;
  const theirs = answer.value.picksFrom === "ffc" ? { picksFrom: "ffc" as const } : {};
  return { ok: true, value: answer.value.players, ...theirs };
}

/** `pickNo`: the pick the page believes is next (the server changes nothing if the board
 * has moved on). `playerId` "unlisted": someone the list doesn't have. */
export function makePick(
  client: Client,
  draftId: string,
  playerId: string,
  pickNo?: number,
): Promise<Answer<PracticeState>> {
  return call<PracticeState>(client, `/${encodeURIComponent(draftId)}/pick`, "POST", {
    playerId,
    ...(pickNo === undefined ? {} : { pickNo }),
  });
}

/** Ends a draft and frees its place. */
export async function endPractice(client: Client, draftId: string): Promise<Answer<null>> {
  return call<null>(client, `/${encodeURIComponent(draftId)}`, "DELETE");
}

/** Ends every draft this person entered by hand (they confirmed; it can't be undone), so a
 * practice draft can start. */
export async function endHandDrafts(client: Client): Promise<Answer<{ ended: number }>> {
  return call<{ ended: number }>(client, "/by-hand", "DELETE");
}

/** Takes the last pick back (by hand), or the person's own last one and every pick after it. */
export function undoPick(
  client: Client,
  draftId: string,
  lastPickNo?: number,
  count = 1,
): Promise<Answer<PracticeState>> {
  return call<PracticeState>(client, `/${encodeURIComponent(draftId)}/undo`, "POST", {
    ...(lastPickNo === undefined ? {} : { lastPickNo }),
    ...(count === 1 ? {} : { count }),
  });
}

/** An auction by hand: who is up for bids (null: nobody), so the panel prices him. */
export function putUpForBids(
  client: Client,
  draftId: string,
  playerId: string | null,
): Promise<Answer<PracticeState>> {
  return call<PracticeState>(client, `/${encodeURIComponent(draftId)}/block`, "POST", { playerId });
}

/** An auction by hand: sale `saleNo`. The next number is a new sale; an earlier one is
 * corrected where it stands. */
export function recordSale(
  client: Client,
  draftId: string,
  sale: {
    readonly playerId: string;
    readonly slot: number;
    readonly price: number;
    readonly saleNo: number;
  },
): Promise<Answer<PracticeState>> {
  return call<PracticeState>(client, `/${encodeURIComponent(draftId)}/sale`, "POST", sale);
}

/** By hand: every player and the picks still open, to check a pasted list against. */
export function handEntry(client: Client, draftId: string): Promise<Answer<PracticeEntry>> {
  return call<PracticeEntry>(client, `/${encodeURIComponent(draftId)}/entry`);
}

/** By hand: several picks at once, all or none. `pickNo`: the one the page believes is next. */
export function enterPicks(
  client: Client,
  draftId: string,
  playerIds: readonly string[],
  pickNo: number,
): Promise<Answer<PracticeState>> {
  return call<PracticeState>(client, `/${encodeURIComponent(draftId)}/picks`, "POST", {
    playerIds,
    pickNo,
  });
}

/** A new draft that goes on from just before the person's pick `pickNo` in a finished one:
 * the same picks before it, and the person on the clock. */
export function practiceAgain(
  client: Client,
  draftId: string,
  pickNo: number,
): Promise<Answer<PracticeState>> {
  return call<PracticeState>(client, `/${encodeURIComponent(draftId)}/again`, "POST", { pickNo });
}

/** In an auction, on the person's turn: put `playerId` up, paying at most `maxBid`. */
export function nominate(
  client: Client,
  draftId: string,
  playerId: string,
  maxBid: number,
): Promise<Answer<PracticeState>> {
  return call<PracticeState>(client, `/${encodeURIComponent(draftId)}/nominate`, "POST", {
    playerId,
    maxBid,
  });
}

/** In an auction: the most the person pays for the player up (0 passes). */
export function placeBid(
  client: Client,
  draftId: string,
  maxBid: number,
): Promise<Answer<PracticeState>> {
  return call<PracticeState>(client, `/${encodeURIComponent(draftId)}/bid`, "POST", { maxBid });
}

/** A typed most-to-pay as a whole number of dollars, or null when it isn't one. */
export function dollars(text: string, most: number): number | null {
  const cleaned = text.trim().replace(/^\$/, "");
  if (!/^\d{1,6}$/.test(cleaned)) return null;
  const value = Number(cleaned);
  return value <= most ? value : null;
}

/** The ESPN leagues the person's extension sent from league pages. */
export function espnLeagues(client: Client): Promise<Answer<readonly EspnLeague[]>> {
  return call<EspnLeague[]>(client, "/espn-leagues");
}

/** Those whose newer read has run out, as their last season ended. A failed read is none. */
export async function lastSeasonLeagues(client: Client): Promise<readonly EspnLeague[]> {
  const answer = await call<EspnLeague[]>(client, "/last-season");
  return answer.ok && Array.isArray(answer.value) ? answer.value : [];
}
