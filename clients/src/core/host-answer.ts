/**
 * Telling "the hosting is off" from "OnTheClock said no".
 *
 * When the hosting stops (a trial ends, a plan changes), the server's address can still
 * answer, but the answer comes from the host, not from OnTheClock: a 404 with
 * `{"status":"error","code":404,"message":"Application not found"}`, or a 502/503/504
 * with an HTML page. Pages that read every 404 as "your league doesn't exist" then send
 * people hunting for a fault in their league.
 *
 * OnTheClock's own errors always carry a `detail` field, so go by the body: the
 * response header (`x-railway-fallback`) may not be readable across sites.
 */

/** What every page says when the host, not OnTheClock, answered. */
export const SERVER_OFF =
  "OnTheClock's server is switched off or restarting. Your league is fine. " +
  "Try again in a few minutes.";

/** The same, for a page that is already showing something and keeps it. */
export const SERVER_OFF_KEPT = `${SERVER_OFF} What you see below is from before.`;

/** The same, for the extension while an ESPN draft is on. */
export const SERVER_OFF_DRAFT = "The server is switched off; trying again.";

/** How the extension's worker reports it in the text of a send result. */
export const SERVER_OFF_RESULT = "the server is switched off";

const HOST_STATUSES: readonly number[] = [404, 502, 503, 504];

/** Whether an answer is worth reading the body of to decide. */
export function mayBeHostAnswer(status: number): boolean {
  return HOST_STATUSES.includes(status);
}

function hasDetail(body: unknown): boolean {
  return typeof body === "object" && body !== null && "detail" in body;
}

/** Pure decision from the status and the body (parsed JSON, or `undefined` when the body
 * was empty, HTML or unreadable). */
export function isHostAnswer(status: number, body: unknown): boolean {
  if (!mayBeHostAnswer(status)) return false;
  if (hasDetail(body)) return false;
  if (status === 404) {
    const message = (body as { message?: unknown } | null | undefined)?.message;
    return (
      typeof body === "object" &&
      body !== null &&
      typeof message === "string" &&
      message.trim().toLowerCase() === "application not found"
    );
  }
  // 502/503/504 without our `detail`: the host's page, an empty body, or a proxy's text.
  return true;
}

/** The part of a fetch answer this needs. `clone` is there on a real one and lets the
 * body be read here and again by the page's own code. A stand-in without it is read
 * with `json()`, which the stand-ins in tests allow twice. */
export interface HostCheckable {
  status: number;
  json(): Promise<unknown>;
  headers?: { get(name: string): string | null };
  clone?(): { text(): Promise<string> };
}

/** True when the answer came from the host, not from OnTheClock. Never throws; never
 * uses up the body the caller is going to read. */
export async function hostAnswered(answer: HostCheckable): Promise<boolean> {
  if (!mayBeHostAnswer(answer.status)) return false;
  // Our own "busy, ask again" answers carry Retry-After; the host's never do.
  if ((answer.headers?.get("Retry-After") ?? null) !== null) return false;
  let body: unknown;
  try {
    if (typeof answer.clone === "function") {
      const text = await answer.clone().text();
      body = text.trim() === "" ? undefined : JSON.parse(text);
    } else {
      body = await answer.json();
    }
  } catch {
    body = undefined;
  }
  return isHostAnswer(answer.status, body);
}
