/**
 * Fetching what the cheat sheet is made from: a Sleeper draft's board and teams
 * (`/live`), the advice (`/advice`) and, for a snake draft, the pick predictions
 * (`/availability`). No browser globals: the page passes its own `fetch` and `sleep`.
 */
import { readableDetail } from "../site/problem-words";
import { hostAnswered, SERVER_OFF } from "../core/host-answer";
import type { DraftSnapshot, Sheet, SheetSettings } from "../core/api.gen";
import { checkServerUrl } from "../core/server-url";
import { NEEDS_HTTPS } from "../stats/load";

export type SheetFetch = (
  url: string,
  init: {
    headers: Record<string, string>;
    signal?: AbortSignal;
    credentials?: "same-origin";
    method?: "GET" | "POST" | "PUT" | "DELETE";
    body?: string;
  },
) => Promise<{
  status: number;
  json(): Promise<unknown>;
  headers?: { get(name: string): string | null };
}>;

export type Failure =
  | { readonly kind: "needs-key"; readonly wrongKey: boolean }
  | { readonly kind: "problem"; readonly message: string };

export type Answered<T> = { readonly kind: "ok"; readonly value: T } | Failure;

export const CALL_TIMEOUT_MS = 30_000;
const MAX_NOT_READY = 6;
const DEFAULT_RETRY_MS = 2_000;
const BASE = "/api/v1/sleeper/drafts";

const UNEXPECTED = "The server answered with something this page doesn't understand.";

export interface Server {
  readonly fetch: SheetFetch;
  readonly baseUrl: string;
  readonly token: string;
  readonly sleep: (ms: number) => Promise<void>;
  readonly timeoutMs?: number;
}

function wait(headerSeconds: string | null | undefined): number {
  const seconds = Number(headerSeconds);
  return Number.isFinite(seconds) && seconds > 0 ? Math.min(seconds, 10) * 1000 : DEFAULT_RETRY_MS;
}

async function once(
  server: Server,
  path: string,
  post?: unknown,
): Promise<{ status: number; body: unknown; retryMs: number } | Failure> {
  const secure = checkServerUrl(server.baseUrl).ok;
  const headers: Record<string, string> = { Accept: "application/json" };
  if (server.token !== "" && secure) headers.Authorization = `Bearer ${server.token}`;
  if (post !== undefined) headers["Content-Type"] = "application/json";
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), server.timeoutMs ?? CALL_TIMEOUT_MS);
  try {
    const answer = await server.fetch(`${server.baseUrl}${path}`, {
      headers,
      signal: controller.signal,
      credentials: "same-origin",
      ...(post === undefined ? {} : { method: "POST" as const, body: JSON.stringify(post) }),
    });
    if (await hostAnswered(answer)) return { kind: "problem", message: SERVER_OFF };
    if (answer.status === 401 || answer.status === 403) {
      return secure || server.token === ""
        ? { kind: "needs-key", wrongKey: server.token !== "" }
        : { kind: "problem", message: NEEDS_HTTPS };
    }
    const body: unknown = await answer.json().catch(() => null);
    return { status: answer.status, body, retryMs: wait(answer.headers?.get("Retry-After")) };
  } catch {
    return { kind: "problem", message: "Couldn't reach the server. Try again in a moment." };
  } finally {
    clearTimeout(timer);
  }
}

function detail(body: unknown): string | null {
  const text = (body as { detail?: unknown } | null)?.detail;
  return typeof text === "string" && text.length <= 300 ? text : null;
}

/** One request (a GET, or a POST of `post`), waiting a few times while the server says
 * it is not ready (503). */
async function get<T>(
  server: Server,
  path: string,
  looksRight: (body: unknown) => body is T,
  post?: unknown,
): Promise<Answered<T>> {
  for (let tries = 1; ; tries++) {
    const answer = await once(server, path, post);
    if ("kind" in answer) return answer;
    if (answer.status === 200) {
      return looksRight(answer.body)
        ? { kind: "ok", value: answer.body }
        : { kind: "problem", message: UNEXPECTED };
    }
    if (answer.status === 503 && tries < MAX_NOT_READY) {
      await server.sleep(answer.retryMs);
      continue;
    }
    if (answer.status === 404) {
      return {
        kind: "problem",
        message: "The server doesn't know that draft. Check the link or number.",
      };
    }
    return {
      kind: "problem",
      message:
        readableDetail(answer.status, detail(answer.body)) ??
        `The server answered ${answer.status}.`,
    };
  }
}

const isObject = (body: unknown): body is Record<string, unknown> =>
  typeof body === "object" && body !== null;

export async function loadBoard(server: Server, draftId: string): Promise<Answered<DraftSnapshot>> {
  const answer = await get(
    server,
    `${BASE}/${encodeURIComponent(draftId)}/live`,
    (b): b is { snapshot: DraftSnapshot } => isObject(b) && isObject(b.snapshot),
  );
  return answer.kind === "ok" ? { kind: "ok", value: answer.value.snapshot } : answer;
}

/** The sheet for the team in `slot` of a Sleeper draft the server follows. */
export function loadSleeperSheet(
  server: Server,
  draftId: string,
  slot: number,
): Promise<Answered<Sheet>> {
  return get(server, `${BASE}/${encodeURIComponent(draftId)}/sheet?slot=${slot}`, isSheet);
}

const isSheet = (b: unknown): b is Sheet =>
  isObject(b) && isObject(b.snapshot) && isObject(b.advice) && Array.isArray(b.board);

/** The sheet for a league described by its settings (ESPN's, or any league's): the
 * server makes up a draft of that league with nothing picked yet. */
export function loadSheetFromSettings(
  server: Server,
  settings: SheetSettings,
): Promise<Answered<Sheet>> {
  return get(server, "/api/v1/sheet", isSheet, settings);
}
