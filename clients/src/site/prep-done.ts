/**
 * A finished practice draft and a printed cheat sheet, kept with the account too (#2979),
 * so the "left to do" list ticks them on every device. The browser's own marks
 * (ready.ts) are written first: with no account or no connection nothing changes.
 */
import { ask, unanswered, type AskInit } from "../core/ask";
import type { HostCheckable } from "../core/host-answer";
// Types only: ready.ts must not ride along into the start page's download.
import type { Printed } from "./ready";

export interface PrepDone {
  /** The league these are for, so another league's are never shown as this one's. */
  readonly league: string;
  /** As the server sent them: GetReady.tsx checks each as it checks the browser's own. */
  readonly practicedAt?: unknown;
  readonly printed?: unknown;
}

type FetchOf<M extends "GET" | "PUT"> = (url: string, init: AskInit<M>) => Promise<HostCheckable>;

const WAIT_MS = 8_000;

const path = (league: string): string => `/api/v1/prep-done/${encodeURIComponent(league)}`;

/** Tell the server what was just done. It never fails the page: `ask` does not throw, and
 * a refusal is left alone. */
export function sendPrepDone(
  fetchFn: FetchOf<"PUT">,
  serverUrl: string,
  token: string,
  league: string,
  done: { readonly practicedAt: number } | { readonly printed: Printed },
): void {
  const asked = { method: "PUT", body: JSON.stringify(done) } as const;
  void ask(fetchFn, serverUrl, token, path(league), asked, WAIT_MS, () => undefined);
}

/** What the server has for a league, or nothing: never done, or no answer to be had. */
export async function readPrepDone(
  fetchFn: FetchOf<"GET">,
  serverUrl: string,
  token: string,
  league: string,
): Promise<PrepDone | undefined> {
  const got = await ask(fetchFn, serverUrl, token, path(league), {}, WAIT_MS, async (answer) => {
    const body = answer.status === 200 ? await answer.json() : null;
    const { practicedAt, printed } = (body ?? {}) as { practicedAt?: unknown; printed?: unknown };
    if ((practicedAt ?? printed ?? null) === null) return undefined;
    return { league, practicedAt, printed };
  });
  return unanswered(got) ? undefined : got;
}
