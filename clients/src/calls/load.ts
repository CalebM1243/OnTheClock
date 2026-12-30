/** Asking for the person's own calls and saving one (`/api/v1/own-calls`). Never throws. */
import type { Call, OwnCalls } from "../core/api.gen";
import type { BoardFetch } from "../board/load";
import { ask, noAnswerProblem, unanswered } from "../core/ask";
import { BAD_ANSWER, errorText } from "../core/words";
import { readableDetail } from "../site/problem-words";

export interface CallServer {
  readonly fetch: BoardFetch;
  readonly serverUrl: string;
  readonly token: string;
}

export type CallsAnswer =
  | { readonly kind: "ok"; readonly value: OwnCalls }
  | { readonly kind: "problem"; readonly message: string };

const PATH = "/api/v1/own-calls";
const TIMEOUT_MS = 30_000;

const looksRight = (body: unknown): body is OwnCalls =>
  typeof body === "object" && body !== null && Array.isArray((body as OwnCalls).calls);

async function send(
  server: CallServer,
  path: string,
  init: { method: "GET" | "PUT" | "DELETE"; body?: string },
): Promise<CallsAnswer> {
  const { fetch, serverUrl, token } = server;
  const got = await ask(
    fetch,
    serverUrl,
    token,
    path,
    init,
    TIMEOUT_MS,
    async (answer): Promise<CallsAnswer> => {
      const body: unknown = await answer.json();
      if (answer.status === 200)
        return looksRight(body)
          ? { kind: "ok", value: body }
          : { kind: "problem", message: BAD_ANSWER };
      const said = (body as { detail?: unknown } | null)?.detail;
      const detail = typeof said === "string" ? said : null;
      const message = readableDetail(answer.status, detail) ?? errorText(answer.status);
      return { kind: "problem", message };
    },
  );
  if (!unanswered(got)) return got;
  const why = noAnswerProblem(got);
  return { kind: "problem", message: why.message };
}

export const loadCalls = (server: CallServer): Promise<CallsAnswer> =>
  send(server, PATH, { method: "GET" });

export const saveCall = (server: CallServer, playerId: string, call: Call): Promise<CallsAnswer> =>
  send(server, `${PATH}/${encodeURIComponent(playerId)}`, {
    method: "PUT",
    body: JSON.stringify(call),
  });

/** Last season's are gone, and the person has read so. */
export const dropEarlier = (server: CallServer): Promise<CallsAnswer> =>
  send(server, `${PATH}/earlier`, { method: "DELETE" });
