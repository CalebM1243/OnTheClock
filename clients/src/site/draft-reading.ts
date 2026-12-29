/**
 * When this account's browser last read a real draft room, as the server keeps it (issue
 * #1358). The only thing asked is our own server. An answer that can't be had (signed
 * out, a key with no account, no connection) is `undefined`: the list then says nothing
 * of it.
 */

import { useEffect, useState } from "preact/hooks";
import { ask, unanswered, type AskInit } from "../core/ask";
import type { HostCheckable } from "../core/host-answer";

export const DRAFT_READING = "/api/v1/account/draft-reading";
/** The person's notes on players (core/tags.ts has the path; a test keeps the two alike). */
export const NOTES = "/api/v1/board/notes";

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

export async function readDraftReadings(
  fetchFn: ReadingFetch,
  serverUrl: string,
  token: string,
): Promise<Readings | undefined> {
  const [room, list] = await Promise.all([
    rooms(fetchFn, serverUrl, token),
    listed(fetchFn, serverUrl, token),
  ]);
  return room === undefined && list === undefined ? undefined : { ...room, ...list };
}

/** The readings once they arrive; asked only when `wanted` (there is a list to put them in). */
export function useDraftReadings(
  fetchFn: ReadingFetch,
  serverUrl: string,
  token: string,
  wanted: boolean,
): Readings | undefined {
  const [found, setFound] = useState<Readings | undefined>(undefined);
  useEffect(() => {
    if (!wanted) return undefined;
    let live = true;
    void readDraftReadings(fetchFn, serverUrl, token).then((readings) => {
      if (live) setFound(readings);
    });
    return () => {
      live = false;
    };
  }, [fetchFn, serverUrl, token, wanted]);
  return found;
}
