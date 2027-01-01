/**
 * Fetching what the cheat sheet is made from: a Sleeper draft's board and teams
 * (`/live`), the advice (`/advice`) and, for a snake draft, the pick predictions
 * (`/availability`). No browser globals: the page passes its own `fetch` and `sleep`.
 */
import { kindIn, type Kind } from "../site/league-kind";
import { readableDetail } from "../site/problem-words";
import { ask, noAnswerProblem, unanswered } from "../core/ask";
import { BAD_ANSWER, NEEDS_HTTPS, errorText } from "../core/words";
import type { BoardOut, BoardPlayer, DraftSnapshot, Sheet, SheetSettings } from "../core/api.gen";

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

const UNEXPECTED = BAD_ANSWER;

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
  const got = await ask(
    server.fetch,
    server.baseUrl,
    server.token,
    path,
    post === undefined ? {} : { method: "POST", body: JSON.stringify(post) },
    server.timeoutMs ?? CALL_TIMEOUT_MS,
    async (answer, { secure }) => {
      if (answer.status === 401 || answer.status === 403) {
        return secure || server.token === ""
          ? ({ kind: "needs-key", wrongKey: server.token !== "" } as const)
          : ({ kind: "problem", message: NEEDS_HTTPS } as const);
      }
      const body: unknown = await answer.json().catch(() => null);
      return { status: answer.status, body, retryMs: wait(answer.headers?.get("Retry-After")) };
    },
  );
  return unanswered(got) ? noAnswerProblem(got) : got;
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
        message: "We can't find that draft. Check the link or number.",
      };
    }
    return {
      kind: "problem",
      message: readableDetail(answer.status, detail(answer.body)) ?? errorText(answer.status),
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
  /** Count the person's own calls on players (#3111). */
  own = false,
): Promise<Answered<Sheet>> {
  const path = `${BASE}/${encodeURIComponent(draftId)}/sheet?slot=${slot}`;
  return get(server, own ? `${path}&own_calls=true` : path, isSheet);
}

const isSheet = (b: unknown): b is Sheet =>
  isObject(b) && isObject(b.snapshot) && isObject(b.advice) && Array.isArray(b.board);

/** The sheet for a league described by its settings (ESPN's, or any league's): the
 * server makes up a draft of that league with nothing picked yet. */
export function loadSheetFromSettings(
  server: Server,
  settings: SheetSettings,
  /** Count the person's own calls on players (#3111). */
  own = false,
): Promise<Answered<Sheet>> {
  return get(server, own ? "/api/v1/sheet?own_calls=true" : "/api/v1/sheet", isSheet, settings);
}

/** What kind of league this is, for the line a dynasty league's sheet carries; `null` when
 * the server can't say. */
export async function loadKind(server: Server, leagueId: string): Promise<Kind | null> {
  const path = `/api/v1/sleeper/leagues/${encodeURIComponent(leagueId)}/format`;
  const answer = await get(server, path, isObject);
  return answer.kind === "ok" ? kindIn(answer.value) : null;
}

/** The season's board, for the names of listed players the sheet doesn't hold (#2538);
 * `null` when it can't be read, and the sheet then only counts them. */
export async function loadListNames(
  server: Server,
  season: string,
): Promise<readonly BoardPlayer[] | null> {
  const path = `/api/v1/board?season=${encodeURIComponent(season)}`;
  const answer = await get(
    server,
    path,
    (b): b is BoardOut => isObject(b) && Array.isArray(b.players),
  );
  return answer.kind === "ok" ? answer.value.players : null;
}
