/** The worker's end of the panel's two reports (#1345, #1182): a fault of the panel, and a
 * shared picture. Fire and forget: nothing waits for it, retries it or says it failed. */
import { DAY_KEY, PER_DAY } from "../core/web-outbox";
import type { ToWorker } from "./protocol";

export type Telling = Extract<ToWorker, { kind: "pageError" | "shared" }>;

export interface TellDeps {
  readonly storage: {
    get(key: string): Promise<Record<string, unknown>>;
    set(items: Record<string, unknown>): Promise<void>;
  };
  readonly server: () => Promise<{ ok: true; url: string; token: string } | { ok: false }>;
  readonly version: string;
  readonly fetch: (url: string, init: RequestInit) => Promise<unknown>;
}

/** Five faults a day from one browser. */
async function underDayLimit(storage: TellDeps["storage"]): Promise<boolean> {
  const day = new Date().toDateString();
  const kept = (await storage.get(DAY_KEY))[DAY_KEY] as { day?: unknown; sent?: unknown };
  const sent = kept?.day === day ? Number(kept.sent) || 0 : 0;
  if (sent >= PER_DAY) return false;
  await storage.set({ [DAY_KEY]: { day, sent: sent + 1 } });
  return true;
}

export async function tellServer(message: Telling, deps: TellDeps): Promise<void> {
  try {
    const server = await deps.server();
    if (!server.ok) return;
    if (message.kind === "pageError" && !(await underDayLimit(deps.storage))) return;
    const [path, body] =
      message.kind === "pageError"
        ? ["/api/v1/page-errors", { ...message.report, extension: deps.version }]
        : ["/api/v1/usage/shared", { card: message.card, how: message.how }];
    await deps.fetch(`${server.url}${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${server.token}` },
      body: JSON.stringify(body),
    });
  } catch {
    // Not told: the next fault or picture is.
  }
}
