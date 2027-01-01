/**
 * The person's word on who is making a team's picks (`PUT .../presence?slot=N`): the
 * platform's autopick, the manager in person, or back to the model's own judgement.
 * The server keeps the word per draft and sends new predictions and advice over the
 * channel by itself; the answer here only says what now holds, so the panel can show
 * it at once.
 */
import { BAD_ANSWER, BUSY, UNREACHABLE, errorText } from "./words";
import { hostAnswered, SERVER_OFF } from "./host-answer";
import type { Presence, TeamPresence } from "./api.gen";
import { Presence_VALUES } from "./api.gen";
import { ESPN_FEED_ID } from "./ids";

/** Long enough for a server that is busy working out a report; short enough that a
 * press that went nowhere says so while the person still remembers pressing. */
export const PRESENCE_TIMEOUT_MS = 10_000;

export type PresenceResult =
  | { readonly ok: true; readonly teams: readonly TeamPresence[] }
  | { readonly ok: false; readonly detail: string };

/** The part of `fetch` that is used. */
export type FetchLike = (
  url: string,
  init: {
    method: "PUT";
    headers: Record<string, string>;
    body: string;
    signal: AbortSignal;
  },
) => Promise<{ readonly ok: boolean; readonly status: number; json(): Promise<unknown> }>;

export interface PresenceDeps {
  readonly fetch: FetchLike;
  /** The server's address, already checked (no trailing slash). */
  readonly baseUrl: string;
  readonly token: string;
  readonly setTimeout: (callback: () => void, ms: number) => unknown;
  readonly clearTimeout: (handle: unknown) => void;
  /** Who to ask about a refused key, on a page; the extension's own words otherwise
   * (they change with the rest of its text, after 29 December). */
  readonly askForKey?: string;
}

export function isPresence(value: unknown): value is Presence {
  return typeof value === "string" && (Presence_VALUES as readonly string[]).includes(value);
}

/** The route for a draft: an ESPN feed or a Sleeper draft. */
export function presencePath(draftId: string, slot: number): string {
  const id = encodeURIComponent(draftId);
  const base = ESPN_FEED_ID.test(draftId)
    ? `/api/v1/espn/feeds/${id}`
    : `/api/v1/sleeper/drafts/${id}`;
  return `${base}/presence?slot=${slot}`;
}

/** Read the server's answer; anything that is not one gives null. */
export function readSaid(value: unknown): TeamPresence[] | null {
  if (typeof value !== "object" || value === null) return null;
  const teams = (value as { teams?: unknown }).teams;
  if (!Array.isArray(teams) || teams.length > 64) return null;
  const out: TeamPresence[] = [];
  for (const team of teams) {
    if (typeof team !== "object" || team === null) return null;
    const { slot, presence } = team as { slot?: unknown; presence?: unknown };
    if (!Number.isInteger(slot) || (slot as number) < 1 || (slot as number) > 64) return null;
    if (!isPresence(presence)) return null;
    out.push({ slot: slot as number, presence });
  }
  return out;
}

function problemFor(
  status: number,
  askForKey = "ask the person who invited you for a new one",
): string {
  if (status === 401 || status === 403)
    return `We couldn't accept your access key or sign-in. Check you copied all of the key (it starts with otc_), or ${askForKey}.`;
  if (status === 404) return "We aren't following this draft or team right now.";
  if (status === 429) return BUSY;
  return errorText(status);
}

/** Tell the server who is making the picks of the team in `slot`. Never throws. */
export async function sayPresence(
  deps: PresenceDeps,
  draftId: string,
  slot: number,
  presence: Presence,
): Promise<PresenceResult> {
  const controller = new AbortController();
  const timer = deps.setTimeout(() => controller.abort(), PRESENCE_TIMEOUT_MS);
  try {
    const reply = await deps.fetch(`${deps.baseUrl}${presencePath(draftId, slot)}`, {
      method: "PUT",
      headers: {
        "Content-Type": "application/json",
        ...(deps.token === "" ? {} : { Authorization: `Bearer ${deps.token}` }),
      },
      body: JSON.stringify({ presence }),
      signal: controller.signal,
    });
    if (!reply.ok && (await hostAnswered(reply))) return { ok: false, detail: SERVER_OFF };
    if (!reply.ok) return { ok: false, detail: problemFor(reply.status, deps.askForKey) };
    const teams = readSaid(await reply.json());
    if (teams === null) return { ok: false, detail: BAD_ANSWER };
    return { ok: true, teams };
  } catch {
    return { ok: false, detail: UNREACHABLE };
  } finally {
    deps.clearTimeout(timer);
  }
}
