/**
 * When this account's browser last read a real draft room, as the server keeps it (issue
 * #1358). The only thing asked is our own server. An answer that can't be had (signed
 * out, a key with no account, no connection) is `undefined`: the list then says nothing
 * of it.
 */
import { useEffect, useState } from "preact/hooks";

import { checkServerUrl } from "../core/server-url";

export const DRAFT_READING = "/api/v1/account/draft-reading";

export interface Reading {
  /** When the room was read (epoch ms). */
  readonly at: number;
  readonly picks: number;
}

/** Per platform: the last reading, or null for never. */
export interface Readings {
  readonly espn: Reading | null;
  readonly sleeper: Reading | null;
}

export type ReadingFetch = (
  url: string,
  init: { headers: Record<string, string>; credentials?: "same-origin" },
) => Promise<{ status: number; json(): Promise<unknown> }>;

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

export async function readDraftReadings(
  fetchFn: ReadingFetch,
  serverUrl: string,
  token: string,
): Promise<Readings | undefined> {
  try {
    // The key goes only to our own server, over a connection that can be trusted.
    const headers: Record<string, string> =
      token === "" || !checkServerUrl(serverUrl).ok ? {} : { Authorization: `Bearer ${token}` };
    const answer = await fetchFn(`${serverUrl}${DRAFT_READING}`, {
      headers,
      credentials: "same-origin",
    });
    if (answer.status !== 200) return undefined;
    const body = (await answer.json()) as Record<string, unknown> | null;
    const espn = readingOf(body?.espn);
    const sleeper = readingOf(body?.sleeper);
    return espn === undefined || sleeper === undefined ? undefined : { espn, sleeper };
  } catch {
    return undefined;
  }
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
