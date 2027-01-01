/** `/api/v1/mate-notes/{league}`: bounded, never throwing, and never sent in the clear. */
import type { BoardFetch, Result } from "../board/load";
import type { MateMark, MateNotes } from "../core/api.gen";
import { ask, noAnswerProblem, unanswered } from "../core/ask";
import { BAD_ANSWER, errorText, NEEDS_HTTPS, TOO_MANY } from "../core/words";

const LOAD_TIMEOUT_MS = 30_000;

export interface MateServer {
  readonly fetch: BoardFetch;
  readonly serverUrl: string;
  readonly token: string;
}

export interface MateSave {
  readonly name: string;
  readonly note: string;
  readonly marks: readonly MateMark[];
}

export function looksLikeMates(body: unknown): MateNotes | undefined {
  const v = body as Partial<MateNotes> | null;
  return Array.isArray(v?.notes) && Array.isArray(v.questions) ? (v as MateNotes) : undefined;
}

/** The key a league's notes are kept under; null for no league. */
export const mateLeague = (platform: string, id: string | null | undefined): string | null =>
  id && ["sleeper", "espn", "yahoo"].includes(platform) ? `${platform}:${id}` : null;

async function send(
  server: MateServer,
  league: string,
  rest: string,
  body?: unknown,
): Promise<Result<MateNotes>> {
  const { fetch, serverUrl, token } = server;
  const path = `/api/v1/mate-notes/${encodeURIComponent(league)}${rest}`;
  const init = body === undefined ? {} : { method: "PUT" as const, body: JSON.stringify(body) };
  const got = await ask(
    fetch,
    serverUrl,
    token,
    path,
    init,
    LOAD_TIMEOUT_MS,
    async (answer, { secure, sent }): Promise<Result<MateNotes>> => {
      const { status } = answer;
      if (status === 401 && !secure) return { kind: "problem", message: NEEDS_HTTPS };
      if (status === 401) return { kind: "needs-key", wrongKey: sent !== "" };
      if (status === 429) return { kind: "problem", message: TOO_MANY };
      if (status !== 200) return { kind: "problem", message: errorText(status) };
      const value = looksLikeMates(await answer.json());
      return value === undefined ? { kind: "problem", message: BAD_ANSWER } : { kind: "ok", value };
    },
  );
  return unanswered(got) ? noAnswerProblem(got) : got;
}

export const loadMates = (server: MateServer, league: string): Promise<Result<MateNotes>> =>
  send(server, league, "");

export const saveMate = (
  server: MateServer,
  league: string,
  managerId: string,
  body: MateSave,
): Promise<Result<MateNotes>> =>
  send(server, league, `/teams/${encodeURIComponent(managerId)}`, body);

/** `managerId` null: the note is thrown away. */
export const answerMate = (
  server: MateServer,
  league: string,
  question: string,
  body: { readonly managerId: string | null; readonly name: string },
): Promise<Result<MateNotes>> => send(server, league, `/questions/${question}`, body);
