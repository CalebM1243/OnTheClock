/**
 * Lineup changes ordered from a phone (issue #2011): this computer asks the server for them,
 * and makes one exactly as it makes one from our own page (lineup-run.ts).
 *
 * The phone's yes waits on the server, which alone decides whether an order is still good: a
 * computer that wakes up hours later is given nothing. What it does get comes with a secret,
 * and only who holds that may start the order and say how it went.
 *
 * Asked on the extension's five-minute alarm, and as soon as the server says to ask again. When
 * the server doesn't answer, has this switched off or says anything else, the five minutes are
 * all that is left.
 */
import { isRecord } from "../core/guards";
import type { SetReply } from "../core/lineup-order";
import type { RememberedLeague } from "./espn-background-state";

export const LINEUP_ASK_ALARM = "ontheclock-lineup-ask";
export const ASK_TIMEOUT_MS = 15_000;
/** Chrome's alarms go no faster; the five-minute alarm covers anything slower. */
export const SOONEST_S = 60;
export const ALARM_S = 300;
/** As many leagues as the server takes in one ask, and orders in one go. */
export const MOST = 20;

type Server = { ok: true; url: string; token: string } | { ok: false; problem: string };

export interface AskDeps {
  readonly server: () => Promise<Server>;
  /** The person's box is ticked and Chrome lets the extension change ESPN lineups. */
  readonly allowed: () => Promise<boolean>;
  readonly leagues: () => Promise<readonly RememberedLeague[]>;
  readonly fetch: (
    url: string,
    init: RequestInit,
  ) => Promise<{ status: number; json(): Promise<unknown> }>;
  /** A change is being made now. */
  readonly busy: () => boolean;
  readonly set: (leagueId: string, order: string, taker: string) => Promise<SetReply>;
  /** Wake the worker this many seconds from now. */
  readonly alarm: (seconds: number) => void;
}

interface Given {
  readonly leagueId: string;
  readonly id: string;
  readonly taker: string;
}

const isKey = (value: unknown): value is string =>
  typeof value === "string" && /^[A-Za-z0-9_-]{32}$/.test(value);

/** The order in the answer, only when it is for a league that was asked about. */
function givenOf(body: Record<string, unknown>, leagues: readonly string[]): Given | null {
  const order = body.order;
  if (!isRecord(order) || !isKey(order.id) || !isKey(order.taker)) return null;
  const leagueId = leagues.find((id) => id === order.leagueId);
  return leagueId === undefined ? null : { leagueId, id: order.id, taker: order.taker };
}

export class LineupAsker {
  private asking: Promise<void> | null = null;

  constructor(private readonly deps: AskDeps) {}

  /** Make every order that waits for this computer, one after the other. Never throws. */
  ask(): Promise<void> {
    this.asking ??= this.all()
      .catch(() => undefined)
      .finally(() => {
        this.asking = null;
      });
    return this.asking;
  }

  private async all(): Promise<void> {
    for (let made = 0; made < MOST; made += 1) {
      // An order taken now would only wait for the change that is being made.
      if (this.deps.busy()) break;
      const said = await this.next();
      if (said === null) return;
      if (said.given === null) {
        if (said.again < ALARM_S) this.deps.alarm(Math.max(said.again, SOONEST_S));
        return;
      }
      await this.deps.set(said.given.leagueId, said.given.id, said.given.taker);
    }
    this.deps.alarm(SOONEST_S);
  }

  private async next(): Promise<{ given: Given | null; again: number } | null> {
    const server = await this.deps.server();
    if (!server.ok || server.token === "" || !(await this.deps.allowed())) return null;
    const known = (await this.deps.leagues()).map((league) => league.leagueId);
    const leagues = known.filter((id) => /^\d{1,12}$/.test(id)).slice(-MOST);
    if (leagues.length === 0) return null;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), ASK_TIMEOUT_MS);
    try {
      const reply = await this.deps.fetch(`${server.url}/api/v1/espn/lineup-orders/next`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${server.token}` },
        body: JSON.stringify({ leagues }),
        signal: controller.signal,
      });
      const body = reply.status === 200 ? await reply.json() : null;
      if (!isRecord(body)) return null;
      const again = Number.isFinite(body.again) ? (body.again as number) : ALARM_S;
      return { given: givenOf(body, leagues), again };
    } finally {
      clearTimeout(timer);
    }
  }
}
