/** What the try-draft routes send (`backend/src/ontheclock/trydraft/pack.py`), and how
 * the page asks for it. */
import type { Option } from "../core/api.gen";

export interface Seen {
  readonly pickNo: number;
  readonly playerId: string;
  readonly name: string;
  readonly position: string | null;
  readonly nflTeam: string | null;
}

export type Choice = Pick<
  Option,
  | "playerId"
  | "name"
  | "position"
  | "nflTeam"
  | "role"
  | "slot"
  | "depth"
  | "replaces"
  | "behindBest"
  | "stays"
  | "nextBest"
>;

export interface Board {
  readonly pickNo: number;
  readonly round: number;
  readonly roundPick: number;
  readonly since: readonly Seen[];
  readonly team: readonly Seen[];
  readonly openSlots: readonly string[];
  readonly orderedBy: string;
  /** Ours first. */
  readonly choices: readonly Choice[];
}

export interface Passed {
  readonly playerId: string;
  readonly name: string;
  readonly position: string | null;
  readonly nflTeam: string | null;
  readonly chance: number | null;
  readonly takenAt: number | null;
}

export interface Result {
  readonly grade: string;
  readonly winRate: number;
  readonly playoffs: number | null;
  readonly team: readonly Seen[];
}

export interface Ending {
  readonly since: readonly Seen[];
  /** Three a turn, in turn order. */
  readonly passed: readonly Passed[];
  readonly result: Result;
}

export interface First {
  readonly pack: string;
  readonly numbersFrom: string | null;
  readonly standsIn: boolean;
  readonly board: Board;
}

/** Four picks end the visit; 12 teams, as the pack is made. */
export const TURNS = 4;
export const TEAMS = 12;

export interface Place {
  readonly pack: string;
  /** A digit a turn: the choice taken. */
  readonly path: string;
}

/** The place in the address (`?d=<pack>.<path>`), or null for the start. */
export function placeFrom(search: string): Place | null {
  const found = /^([0-9a-f]{16})\.([0-3]{1,4})$/.exec(new URLSearchParams(search).get("d") ?? "");
  return found === null ? null : { pack: found[1] as string, path: found[2] as string };
}

export function placeQuery(place: Place): string {
  return `?d=${place.pack}.${place.path}`;
}

export type TryFetch = (url: string, init?: RequestInit) => Promise<Response>;

/** "gone": the server has no such answer (or not for us). "failed": ask again. */
export type Answer<T> = { readonly ok: T } | { readonly error: "gone" | "failed" };

const TIMEOUT_MS = 15_000;

export async function ask<T>(fetchFn: TryFetch, url: string): Promise<Answer<T>> {
  try {
    const answer = await fetchFn(url, { signal: AbortSignal.timeout(TIMEOUT_MS) });
    if (answer.status === 404 || answer.status === 401) return { error: "gone" };
    if (!answer.ok) return { error: "failed" };
    return { ok: (await answer.json()) as T };
  } catch {
    return { error: "failed" };
  }
}

export const FIRST_URL = "/api/v1/try";

export function answerUrl(place: Place): string {
  return `${FIRST_URL}/${place.pack}/${place.path}`;
}

/** An ending read to compare with, or read again: the mark keeps it out of the count of
 * finished drafts. */
export function compareUrl(place: Place): string {
  return `${answerUrl(place)}?compare=1`;
}
