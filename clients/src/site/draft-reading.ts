/**
 * When this account's browser last read a real draft room, as the server keeps it (issue
 * #1358). The only thing asked is our own server. An answer that can't be had (signed
 * out, a key with no account, no connection) is `undefined`: the list then says nothing
 * of it.
 */

import { useEffect, useState } from "preact/hooks";
import { ask, unanswered, type AskInit } from "../core/ask";
import type { HostCheckable } from "../core/host-answer";
import { readPrepDone, type PrepDone } from "./prep-done";

export const DRAFT_READING = "/api/v1/account/draft-reading";
/** The person's notes on players (core/tags.ts has the path; a test keeps the two alike). */
export const NOTES = "/api/v1/board/notes";
const PLANS = "/api/v1/plans";

export interface Reading {
  /** When the room was read (epoch ms). */
  readonly at: number;
  readonly picks: number;
}

/** What our server knows of the person's getting ready. A part it couldn't say is left out,
 * and the list then says nothing of it. */
export interface Readings {
  /** Per platform: the last reading, or null for never. */
  readonly espn?: Reading | null;
  readonly sleeper?: Reading | null;
  /** How many players are on My list. */
  readonly listed?: number;
  /** How many rounds of the league's own plan have a player. */
  readonly planned?: number;
  /** The same for the roster spots of an auction's plan. */
  readonly plannedSpots?: number;
  /** The league's practice draft and printed sheet as the account has them (#2979). */
  readonly done?: PrepDone;
}

export type ReadingFetch = (url: string, init: AskInit<"GET">) => Promise<HostCheckable>;

/** A server that takes longer than this is given up on: the line shows without the item. */
const WAIT_MS = 8_000;

/** `null` for never, `undefined` for nonsense. */
function readingOf(value: unknown): Reading | null | undefined {
  if (value === null) return null;
  if (typeof value !== "object") return undefined;
  const { at, picks } = value as Record<string, unknown>;
  const when = typeof at === "string" ? Date.parse(at) : Number.NaN;
  return Number.isFinite(when) && typeof picks === "number" && picks > 0
    ? { at: when, picks }
    : undefined;
}

async function rooms(
  fetchFn: ReadingFetch,
  serverUrl: string,
  token: string,
): Promise<Readings | undefined> {
  const got = await ask(fetchFn, serverUrl, token, DRAFT_READING, {}, WAIT_MS, async (answer) => {
    if (answer.status !== 200) return undefined;
    const body = (await answer.json()) as Record<string, unknown> | null;
    const espn = readingOf(body?.espn);
    const sleeper = readingOf(body?.sleeper);
    return espn === undefined || sleeper === undefined ? undefined : { espn, sleeper };
  });
  return unanswered(got) ? undefined : got;
}

/** The size of My list, or nothing where the server couldn't say. The notes are read here
 * with no more than that needs: every page's header carries this file. */
async function listed(
  fetchFn: ReadingFetch,
  serverUrl: string,
  token: string,
): Promise<Pick<Readings, "listed"> | undefined> {
  const got = await ask(fetchFn, serverUrl, token, NOTES, {}, WAIT_MS, async (answer) => {
    const notes = answer.status === 200 ? await answer.json() : null;
    if (!Array.isArray(notes)) return undefined;
    // Target, My bargain and Watch are the list (core/my-list.ts); Avoid is not on it.
    const on = notes.filter((one) =>
      /^(target|sleeper|watch)$/.test(String((one as { tag?: unknown } | null)?.tag)),
    );
    return { listed: on.length };
  });
  return unanswered(got) ? undefined : got;
}

/** How many of these rounds, or spots, have a player. */
const filled = (parts: unknown): number =>
  !Array.isArray(parts)
    ? 0
    : parts.filter((part) => {
        const players = (part as { players?: unknown } | null)?.players;
        return Array.isArray(players) && players.length > 0;
      }).length;

/** How many rounds and spots of `league`'s plan have a player, or nothing where it couldn't be said. */
async function planned(
  fetchFn: ReadingFetch,
  serverUrl: string,
  token: string,
  league: string,
): Promise<Pick<Readings, "planned" | "plannedSpots"> | undefined> {
  const path = `${PLANS}/${encodeURIComponent(league)}`;
  const got = await ask(fetchFn, serverUrl, token, path, {}, WAIT_MS, async (answer) => {
    const body = answer.status === 200 ? await answer.json() : null;
    const { rounds, spots } = (body ?? {}) as { rounds?: unknown; spots?: unknown };
    if (!Array.isArray(rounds)) return undefined;
    return { planned: filled(rounds), plannedSpots: filled(spots) };
  });
  return unanswered(got) ? undefined : got;
}

async function done(
  fetchFn: ReadingFetch,
  serverUrl: string,
  token: string,
  league: string | undefined,
): Promise<Pick<Readings, "done"> | undefined> {
  if (league === undefined) return undefined;
  const found = await readPrepDone(fetchFn, serverUrl, token, league);
  return found === undefined ? undefined : { done: found };
}

/** What of `parts` could be said, as one; undefined when nothing could. */
const joined = (parts: readonly (Readings | undefined)[]): Readings | undefined =>
  parts.every((part) => part === undefined) ? undefined : (Object.assign({}, ...parts) as Readings);

/** `league` (`sleeper:123`) is the one whose plan and ticks to read; without it neither is
 * asked for. */
export async function readDraftReadings(
  fetchFn: ReadingFetch,
  serverUrl: string,
  token: string,
  league?: string,
): Promise<Readings | undefined> {
  const parts = await Promise.all([
    rooms(fetchFn, serverUrl, token),
    listed(fetchFn, serverUrl, token),
    league === undefined ? undefined : planned(fetchFn, serverUrl, token, league),
    done(fetchFn, serverUrl, token, league),
  ]);
  return joined(parts);
}

/** The readings once they arrive; asked only when `wanted` (there is a list to put them in).
 * With `whole` false only what a count of what is left needs is asked for: the draft rooms
 * and the league's ticks. Every page has that count in its header. */
export function useDraftReadings(
  fetchFn: ReadingFetch,
  serverUrl: string,
  token: string,
  wanted: boolean,
  { league, whole }: { readonly league?: string | undefined; readonly whole: boolean },
): Readings | undefined {
  // Kept with its league: another league's plan must not tick this one's. What was read of
  // this one stays up while more is asked for.
  const [found, setFound] = useState<{ league: string | undefined; readings?: Readings }>();
  useEffect(() => {
    if (!wanted) return undefined;
    let live = true;
    const read = whole
      ? readDraftReadings(fetchFn, serverUrl, token, league)
      : Promise.all([
          rooms(fetchFn, serverUrl, token),
          done(fetchFn, serverUrl, token, league),
        ]).then(joined);
    void read.then((readings) => {
      if (live) setFound({ league, ...(readings === undefined ? {} : { readings }) });
    });
    return () => {
      live = false;
    };
  }, [fetchFn, serverUrl, token, wanted, league, whole]);
  return found !== undefined && found.league === league ? found.readings : undefined;
}
