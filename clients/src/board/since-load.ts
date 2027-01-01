/** "Since you last looked" (issue #2708): the read and Got it. No browser globals here. */
import type { ChangedPlayerOut, SinceOut } from "../core/api.gen";
import { ask, unanswered } from "../core/ask";
import { LOAD_TIMEOUT_MS } from "../keepers/ask";
import type { BoardFetch } from "./load";

export type { ChangedPlayerOut, SinceOut };

const PATH = "/api/v1/board/since";

const looks = (body: SinceOut | null): body is SinceOut =>
  body !== null &&
  typeof body.off === "boolean" &&
  typeof body.hasList === "boolean" &&
  Array.isArray(body.players);

/** `from`: a day to look back to (the visit is then not noted). `null` for any failure:
 * the card is an extra, and a page does without it. */
export async function askSince(
  fetch: BoardFetch,
  baseUrl: string,
  token: string,
  from: string | null = null,
): Promise<SinceOut | null> {
  const path = from === null ? PATH : `${PATH}?from=${from}`;
  const got = await ask(fetch, baseUrl, token, path, {}, LOAD_TIMEOUT_MS, async (answer) => {
    if (answer.status !== 200) return null;
    const body = (await answer.json().catch(() => null)) as SinceOut | null;
    return looks(body) ? body : null;
  });
  return unanswered(got) ? null : got;
}

/** Whether the server noted it. */
export async function sayGotIt(fetch: BoardFetch, baseUrl: string, token: string) {
  const got = await ask(
    fetch,
    baseUrl,
    token,
    `${PATH}/got-it`,
    { method: "POST" },
    LOAD_TIMEOUT_MS,
    (answer) => Promise.resolve(answer.status === 204),
  );
  return !unanswered(got) && got;
}
