/**
 * The "how long is he out" page's read (`GET /api/v1/time-out`). No browser globals: the
 * page passes its own `fetch`. Never throws, and gives up after a timeout.
 */
import type { TimeOut } from "../core/api.gen";
import { ask, noAnswerProblem, unanswered } from "../core/ask";
import { BAD_ANSWER, NEEDS_HTTPS, TOO_MANY, errorText } from "../core/words";
import type { LeagueFetch } from "../league/load";

export type Position = TimeOut["position"];

export interface Choice {
  readonly part: string;
  readonly position: Position;
}

export type Loaded =
  | { readonly kind: "ok"; readonly timeOut: TimeOut }
  | { readonly kind: "needs-key"; readonly wrongKey: boolean }
  | { readonly kind: "problem"; readonly message: string };

export const TIMEOUT_MS = 20_000;

export function timeOutPath(choice: Choice): string {
  return `/api/v1/time-out?part=${encodeURIComponent(choice.part)}&position=${choice.position}`;
}

function isTimeOut(body: unknown): body is TimeOut {
  const value = body as Partial<TimeOut> | null;
  return Array.isArray(value?.parts) && Array.isArray(value?.hurt) && value?.everyone !== undefined;
}

async function read(
  answer: { status: number; json(): Promise<unknown> },
  sent: string,
): Promise<Loaded> {
  if (answer.status === 401) return { kind: "needs-key", wrongKey: sent !== "" };
  if (answer.status === 429) return { kind: "problem", message: TOO_MANY };
  if (answer.status !== 200) return { kind: "problem", message: errorText(answer.status) };
  const body: unknown = await answer.json().catch(() => null);
  return isTimeOut(body) ? { kind: "ok", timeOut: body } : { kind: "problem", message: BAD_ANSWER };
}

export async function loadTimeOut(
  fetch: LeagueFetch,
  serverUrl: string,
  token: string,
  choice: Choice,
): Promise<Loaded> {
  const got = await ask(
    fetch,
    serverUrl,
    token,
    timeOutPath(choice),
    {},
    TIMEOUT_MS,
    async (answer, { secure, sent }): Promise<Loaded> => {
      const loaded = await read(answer, sent);
      return loaded.kind === "needs-key" && !secure
        ? { kind: "problem", message: NEEDS_HTTPS }
        : loaded;
    },
  );
  return unanswered(got) ? noAnswerProblem(got) : got;
}
