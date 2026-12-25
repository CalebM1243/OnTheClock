/**
 * One request from a page to our server: the key only to a secure address, a time limit,
 * and telling apart "the server is switched off" and "no answer". What an answer means
 * is the caller's to say. No browser globals here: the caller passes its own `fetch`.
 */
import { hostAnswered, SERVER_OFF, type HostCheckable } from "./host-answer";
import { checkServerUrl } from "./server-url";
import { UNREACHABLE } from "./words";

export type Method = "GET" | "POST" | "PUT" | "DELETE";

export interface AskInit<M extends Method = Method> {
  headers: Record<string, string>;
  signal: AbortSignal;
  credentials: "same-origin";
  method?: M;
  body?: string;
}

export interface Asked<M extends Method = Method> {
  readonly method?: M;
  readonly body?: string;
  /** Statuses the caller reads itself, without asking whether the host answered. */
  readonly ownAnswer?: (status: number) => boolean;
}

/** Why there is no answer to read: the hosting is off, or nothing came back in time. */
export interface NoAnswer {
  readonly noAnswer: "off" | "unreachable";
}

/** How the request went out: `sent` is the key sent with it ("" if none). */
export interface Sent {
  readonly secure: boolean;
  readonly sent: string;
}

/** Ask for `path` and hand the answer to `read`, which runs inside the time limit, so a
 * body that never ends is given up on too. Never throws. */
export async function ask<A extends HostCheckable, R, M extends Method>(
  fetchFn: (url: string, init: AskInit<M>) => Promise<A>,
  baseUrl: string,
  token: string,
  path: string,
  asked: Asked<NoInfer<M>>,
  timeoutMs: number,
  read: (answer: A, how: Sent) => R | Promise<R>,
): Promise<R | NoAnswer> {
  const secure = checkServerUrl(baseUrl).ok;
  const sent = secure ? token : "";
  const headers: Record<string, string> = {
    Accept: "application/json",
    ...keyHeaders(baseUrl, token),
  };
  if (asked.body !== undefined) headers["Content-Type"] = "application/json";
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const answer = await fetchFn(`${baseUrl}${path}`, {
      headers,
      signal: controller.signal,
      credentials: "same-origin",
      ...(asked.method === undefined ? {} : { method: asked.method }),
      ...(asked.body === undefined ? {} : { body: asked.body }),
    });
    const own = asked.ownAnswer?.(answer.status) === true;
    if (!own && (await hostAnswered(answer))) return { noAnswer: "off" };
    return await read(answer, { secure, sent });
  } catch {
    return { noAnswer: "unreachable" };
  } finally {
    clearTimeout(timer);
  }
}

/** The key's header for a request to `baseUrl`: none without a key, or to an address the
 * key may not go to. For the few calls that don't go through `ask`. */
export function keyHeaders(baseUrl: string, token: string): Record<string, string> {
  return token === "" || !checkServerUrl(baseUrl).ok ? {} : { Authorization: `Bearer ${token}` };
}

export function unanswered(value: unknown): value is NoAnswer {
  return typeof value === "object" && value !== null && "noAnswer" in value;
}

/** The usual words for no answer, as the problem a page shows. */
export function noAnswerProblem(none: NoAnswer): { kind: "problem"; message: string } {
  return { kind: "problem", message: none.noAnswer === "off" ? SERVER_OFF : UNREACHABLE };
}
