/**
 * What "Set my lineup on ESPN" says and asks (issue #2010): the server keeps the change, the
 * browser extension makes it, and this talks to both. Nothing here reaches ESPN.
 */
import type { NoticeOut, OrderOut } from "../core/api.gen";
import { ask, unanswered } from "../core/ask";
import { isRecord } from "../core/guards";
import {
  type HelloReply,
  LINEUP_ORDER_MESSAGE,
  type OrderReason,
  type SetReply,
} from "../core/lineup-order";
import { seatName } from "./cover";
import type { LineupStep } from "./hand-steps";
import { LOAD_TIMEOUT_MS, type LeagueFetch } from "./load";

export interface Server {
  readonly fetch: LeagueFetch;
  readonly serverUrl: string;
  readonly token: string;
}

/** How long the extension may take to say it is there, and to make a change. */
export const HELLO_MS = 3000;
export const SET_MS = 90_000;

const NOTICE = "/api/v1/espn/lineup-notice";
export const ordersPath = (leagueId: string): string =>
  `/api/v1/espn/leagues/${encodeURIComponent(leagueId)}/lineup/orders`;

/** The status and the JSON; status 0 for no answer. Never throws. */
export async function call(
  server: Server,
  path: string,
  method: "GET" | "PUT" | "POST",
  body?: object,
) {
  const got = await ask(
    server.fetch,
    server.serverUrl,
    server.token,
    path,
    { method, ...(body === undefined ? {} : { body: JSON.stringify(body) }) },
    LOAD_TIMEOUT_MS,
    async (answer) => ({
      status: answer.status,
      body: await answer.json().catch((): unknown => null),
    }),
  );
  return unanswered(got) ? { status: 0, body: null } : got;
}

function noticeOf(got: { status: number; body: unknown }): NoticeOut | null {
  const { status, body } = got;
  const whole =
    status === 200 &&
    isRecord(body) &&
    typeof body.text === "string" &&
    typeof body.version === "string" &&
    typeof body.agreed === "boolean" &&
    Array.isArray(body.extensions);
  return whole ? (body as unknown as NoticeOut) : null;
}

/** The words to agree to first; "off" when setting a lineup is switched off or there are no
 * words; null when the server can't say. */
export async function loadNotice(server: Server): Promise<NoticeOut | "off" | null> {
  const got = await call(server, NOTICE, "GET");
  const notice = noticeOf(got);
  return got.status === 404 || notice?.text === "" ? "off" : notice;
}

export async function agree(server: Server, version: string): Promise<NoticeOut | null> {
  return noticeOf(await call(server, NOTICE, "PUT", { version }));
}

export function orderOf(body: unknown): OrderOut | null {
  const whole =
    isRecord(body) &&
    typeof body.id === "string" &&
    typeof body.state === "string" &&
    Array.isArray(body.moves) &&
    body.moves.every(
      (m) => isRecord(m) && typeof m.name === "string" && typeof m.spot === "string",
    );
  return whole ? (body as unknown as OrderOut) : null;
}

/** `no`: switched off, or the words have changed since; ask for them again. */
export type Ordered =
  { readonly order: OrderOut } | { readonly problem: string; readonly no: boolean };

export const NOT_ORDERED = "Handcuff didn't answer, so nothing was changed. Try again.";

/** Ask for a change, or for one that was made to be put back. It is only kept: nothing
 * happens until the person confirms it. */
export async function order(
  server: Server,
  leagueId: string,
  what: { week: number; steps: readonly OrderStep[] } | { week: number; undo: string },
): Promise<Ordered> {
  const { status, body } = await call(server, ordersPath(leagueId), "POST", what);
  const made = status === 200 ? orderOf(body) : null;
  if (made !== null && made.moves.length > 0) return { order: made };
  const said = isRecord(body) && status === 409 ? body.detail : undefined;
  const problem = typeof said === "string" && said !== "" ? said : NOT_ORDERED;
  return { problem, no: status === 403 || status === 404 };
}

export async function readOrder(server: Server, one: OrderOut): Promise<OrderOut | null> {
  const { status, body } = await call(server, `${ordersPath(one.leagueId)}/${one.id}`, "GET");
  return status === 200 ? orderOf(body) : null;
}

export interface OrderStep {
  readonly player: number;
  readonly slot: string;
  readonly out: number | null;
}

/** ESPN's player numbers. Null: a move has no spot, or somebody has no number, and then the
 * person sets the lineup on ESPN as before. */
export function orderSteps(steps: readonly LineupStep[]): OrderStep[] | null {
  const made = steps.map(({ slot, player, out }) => ({
    slot,
    player: Number(player.playerId),
    out: out === null ? null : Number(out.playerId),
  }));
  const good = made.every(
    (s) => s.slot !== null && Number.isInteger(s.player) && Number.isInteger(s.out ?? 0),
  );
  return good && made.length > 0 ? (made as OrderStep[]) : null;
}

type Send = (id: string, message: object, reply: (answer: unknown) => void) => void;
interface Runtime {
  readonly sendMessage?: Send;
  readonly lastError?: unknown;
}

/** Chrome's way to the extension: there only when one that lets this page write is installed,
 * so never on a phone. */
const runtime = (): Runtime | undefined =>
  (globalThis as { chrome?: { runtime?: Runtime } }).chrome?.runtime;

export const canAskExtension = (): boolean => typeof runtime()?.sendMessage === "function";

function tell(id: string, message: object, timeoutMs: number): Promise<unknown> {
  return new Promise((resolve) => {
    const timer = setTimeout(() => resolve(undefined), timeoutMs);
    const done = (answer: unknown): void => {
      clearTimeout(timer);
      resolve(answer);
    };
    try {
      const chrome = runtime();
      chrome?.sendMessage?.(id, { kind: LINEUP_ORDER_MESSAGE, ...message }, (answer) => {
        void chrome.lastError; // read, or Chrome writes it to the console
        done(answer);
      });
    } catch {
      done(undefined);
    }
  });
}

export interface Found extends HelloReply {
  readonly id: string;
}

async function hello(id: string): Promise<Found | null> {
  const said = await tell(id, { action: "hello" }, HELLO_MS);
  return isRecord(said) && typeof said.signedIn === "boolean" && typeof said.allowed === "boolean"
    ? { id, signedIn: said.signedIn, allowed: said.allowed }
    : null;
}

/** The extension in this browser, a signed-in one first; null when there is none. */
export async function findExtension(ids: readonly string[]): Promise<Found | null> {
  if (!canAskExtension()) return null;
  const all = (await Promise.all(ids.map(hello))).filter((found) => found !== null);
  return all.find((found) => found.signedIn) ?? all[0] ?? null;
}

/** Opens the extension's page with the box that lets it change a lineup. */
export const askToAllow = (id: string): Promise<unknown> => tell(id, { action: "allow" }, HELLO_MS);

const STATES = ["done", "refused", "unknown", "busy", "not-allowed", "signed-out"];

/** Have the extension make the change. Asked once: with no answer from it, the server is
 * asked what became of the change, and if that doesn't say either, nobody knows. */
export async function setOnEspn(server: Server, id: string, one: OrderOut): Promise<SetReply> {
  const { leagueId } = one;
  const said = await tell(id, { action: "set", leagueId, order: one.id }, SET_MS);
  if (isRecord(said) && STATES.includes(said.state as string)) return said as unknown as SetReply;
  const now = await readOrder(server, one);
  if (now?.state === "done") return { state: "done" };
  if (now?.state === "refused") return { state: "refused", reason: now.reason ?? "refused" };
  return { state: "unknown", reason: "no_answer" };
}

const NOTHING = "Nothing was changed.";

const REFUSED: Record<OrderReason, string> = {
  changed: `Your team on ESPN isn't as it was here. ${NOTHING} Look at the new advice, then try again.`,
  started: `A game has started, so one of these players can't move. ${NOTHING}`,
  not_yours: `Open this league on ESPN once in this browser, then try again. ${NOTHING}`,
  signed_out: `You are signed out of ESPN in this browser. Sign in there, then try again. ${NOTHING}`,
  no_answer: `ESPN didn't answer. ${NOTHING} Try again.`,
  not_shown: "ESPN doesn't show the change yet. Check your lineup on ESPN.",
  refused: `ESPN said no to these moves. ${NOTHING}`,
  late: "This change is too old or was already used. Check your lineup, then try again.",
  off: `Setting your lineup from here is switched off for now. ${NOTHING} Set it on ESPN.`,
  no_leave: `Handcuff didn't answer. ${NOTHING} Try again.`,
  no_computer: `Your computer didn't pick this up in time. ${NOTHING} Set it on ESPN.`,
  replaced: "A newer change took this one's place.",
  cancelled: `You took it back. ${NOTHING}`,
};

/** The same, where the person's computer made the change and they hold a phone. */
const ON_COMPUTER: Partial<Record<OrderReason, string>> = {
  not_yours: `Open this league on ESPN once on your computer, then try again. ${NOTHING}`,
  signed_out: `Your computer is signed out of ESPN. ${NOTHING} Set it on ESPN.`,
  no_answer: `ESPN didn't answer your computer. ${NOTHING} Try again.`,
  late: `Your computer didn't finish in time. ${NOTHING} Set it on ESPN.`,
};

export const phoneWords = (reply: Exclude<SetReply, { state: "done" }>): string =>
  (reply.state === "refused" ? ON_COMPUTER[reply.reason] : undefined) ?? endWords(reply);

/** The extension was refused though all is on and agreed to for the person on this page. */
export const OTHER_ACCOUNT = `Sign in to the Handcuff extension with the same account as here. ${NOTHING}`;
export const SWITCHED_OFF = REFUSED.off;

/** What came of it, in words, for every end but "done". */
export function endWords(reply: Exclude<SetReply, { state: "done" }>): string {
  switch (reply.state) {
    case "refused":
      return REFUSED[reply.reason];
    case "unknown":
      return reply.reason === "not_shown"
        ? REFUSED.not_shown
        : "ESPN didn't answer. Check your lineup on ESPN before you try again.";
    case "busy":
      return "Another change is still being made. Wait a moment, then try again.";
    case "not-allowed":
      return `Chrome doesn't let the extension do this yet. ${NOTHING}`;
    case "signed-out":
      return `Sign in to the Handcuff extension first. ${NOTHING}`;
  }
}

export function moveText(move: OrderOut["moves"][number]): string {
  return move.spot === "BN"
    ? `${move.name} to your bench`
    : `${move.name} to ${seatName(move.spot)}`;
}
