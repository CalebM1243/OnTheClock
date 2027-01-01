/**
 * Who makes an ESPN lineup change: the browser extension here, or, for somebody on a phone,
 * the one on their computer, which comes to the server for it (issue #2011). Nothing here
 * reaches ESPN.
 */
import type { ComputerOut, NoticeOut, OrderOut } from "../core/api.gen";
import { isRecord } from "../core/guards";
import type { SetReply } from "../core/lineup-order";
import {
  call,
  findExtension,
  type Found,
  NOT_ORDERED,
  orderOf,
  ordersPath,
  readOrder,
  type Server,
  setOnEspn,
} from "./espn-set";

export type Way =
  | { readonly kind: "here"; readonly found: Found }
  | { readonly kind: "phone"; readonly computer: ComputerOut };

/** How often the page asks what became of a change it sent. */
export const ASK_MS = 3000;
/** With no answer from the server for this many asks in a row, nobody knows. */
const MOST_LOST = 20;

async function loadComputer(server: Server): Promise<ComputerOut | null> {
  const { status, body } = await call(server, "/api/v1/espn/lineup-computer", "GET");
  const whole =
    status === 200 &&
    isRecord(body) &&
    typeof body.here === "boolean" &&
    typeof body.every === "number";
  return whole ? (body as unknown as ComputerOut) : null;
}

/** The extension in this browser before any other computer's; null when there is neither. */
export async function findWay(
  server: Server,
  notice: NoticeOut,
  phone: boolean,
): Promise<Way | null> {
  const found = await findExtension(notice.extensions);
  if (found !== null) return { kind: "here", found };
  const computer = phone ? await loadComputer(server) : null;
  return computer === null ? null : { kind: "phone", computer };
}

const pause = (ms: number): Promise<void> => new Promise((done) => setTimeout(done, ms));

/** The server gave no order back: nothing was sent, and why. */
export interface NotSent {
  readonly problem: string;
}

/** The yes. Null: no answer at all, so it may have arrived. */
async function send(server: Server, one: OrderOut): Promise<OrderOut | NotSent | null> {
  const got = await call(server, `${ordersPath(one.leagueId)}/${one.id}/send`, "POST");
  if (got.status === 0) return null;
  const sent = got.status === 200 ? orderOf(got.body) : null;
  if (sent !== null) return sent;
  const said = isRecord(got.body) && got.status === 409 ? got.body.detail : undefined;
  return { problem: typeof said === "string" && said !== "" ? said : NOT_ORDERED };
}

/** How a sent order ended; null while it goes on. */
function endOf(now: OrderOut): SetReply | NotSent | null {
  if (now.state === "done") return { state: "done" };
  if (now.state === "refused" || now.state === "unknown")
    return { state: now.state, reason: now.reason ?? "no_answer" };
  // It waits, but nobody sent it: the yes never reached the server.
  return now.state === "waiting" && now.secondsLeft === null ? { problem: NOT_ORDERED } : null;
}

async function byComputer(
  server: Server,
  one: OrderOut,
  onNow: (now: OrderOut) => void,
): Promise<SetReply | NotSent> {
  const sent = await send(server, one);
  if (sent !== null && "problem" in sent) return sent;
  let now = sent;
  for (let lost = 0; lost < MOST_LOST; lost = now === null ? lost + 1 : 0) {
    const end = now === null ? null : endOf(now);
    if (end !== null) return end;
    if (now !== null) onNow(now);
    await pause(ASK_MS);
    now = await readOrder(server, one);
  }
  return { state: "unknown", reason: "no_answer" };
}

/** Has the change made, after the person's yes. `onNow`: how it stands, while it waits for a
 * computer. */
export function carryOut(
  server: Server,
  way: Way,
  one: OrderOut,
  onNow: (now: OrderOut) => void,
): Promise<SetReply | NotSent> {
  return way.kind === "here"
    ? setOnEspn(server, way.found.id, one)
    : byComputer(server, one, onNow);
}

/** Ask for one that still waits back. What came of it is seen at the next ask. */
export const takeBack = (server: Server, one: OrderOut): Promise<unknown> =>
  call(server, `${ordersPath(one.leagueId)}/${one.id}/cancel`, "POST");

const plural = (n: number, what: string): string => `${n} ${what}${n === 1 ? "" : "s"}`;

function agoText(seconds: number): string {
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return plural(minutes, "minute");
  const hours = Math.round(minutes / 60);
  return hours < 48 ? plural(hours, "hour") : plural(Math.round(hours / 24), "day");
}

/** Why no computer can make the change now. */
export function awayWords(computer: ComputerOut): string {
  const { seenSeconds } = computer;
  return seenSeconds === null
    ? "To set it from your phone, first turn on lineup changes in the Handcuff extension on your computer."
    : `Your computer was last seen ${agoText(seenSeconds)} ago, so it can't make the change now. Turn it on and open Chrome, or set your lineup on ESPN.`;
}

export const everyText = (computer: ComputerOut): string =>
  `It looks for changes every ${computer.every <= 60 ? "minute" : plural(Math.round(computer.every / 60), "minute")}.`;

export function leftText(secondsLeft: number | null): string {
  const minutes = Math.ceil((secondsLeft ?? 0) / 60);
  return minutes <= 1
    ? "If it doesn't come within a minute, nothing is changed."
    : `If it doesn't come within ${minutes} minutes, nothing is changed.`;
}
