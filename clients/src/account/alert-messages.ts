/** The server's list of the messages sent in the last two weeks (`/api/v1/alerts/messages`,
 * docs/ALERTS.md). */
import { ask, unanswered } from "../core/ask";
import type { MessageOut } from "../core/api.gen";
import { LOAD_TIMEOUT_MS, type LeagueFetch } from "../league/load";

const PATH = "/api/v1/alerts/messages";

function isMessage(value: unknown): value is MessageOut {
  const m = value as Partial<MessageOut> | null;
  return (
    typeof m?.at === "number" &&
    typeof m.title === "string" &&
    typeof m.body === "string" &&
    typeof m.url === "string" &&
    typeof m.sent === "boolean" &&
    typeof m.kind === "string"
  );
}

/** Read the messages, or delete them all. `null`: that couldn't be done. Never throws. */
export async function messages(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  method: "GET" | "DELETE" = "GET",
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<readonly MessageOut[] | null> {
  try {
    const got = await ask(
      fetchFn,
      baseUrl,
      token,
      PATH,
      { method },
      timeoutMs,
      async (answer): Promise<readonly MessageOut[] | null> => {
        if (answer.status !== 200) return null;
        const body = (await answer.json()) as { messages?: unknown } | null;
        return Array.isArray(body?.messages) ? body.messages.filter(isMessage) : null;
      },
    );
    return unanswered(got) ? null : got;
  } catch {
    return null;
  }
}
