/**
 * One confirmed lineup change from start to end (issue #2010), in the worker:
 *
 * the order from the server, the team from ESPN, the check (lineup-write.ts), the server's
 * leave (once per order, and the switch that stops all of this), the one request to ESPN
 * (espn-write.ts), then the team from ESPN again. "Done" is said only when that last read
 * shows it. Runs only for a change the person said yes to: when our own site asks, or for one
 * ordered from their phone (lineup-ask.ts), which also has a `taker`, the server's word that
 * the order is this computer's.
 */
import type { OrderOut } from "../core/api.gen";
import { leagueViewsUrl } from "../core/espn-waivers";
import { isRecord } from "../core/guards";
import type { OrderReason, SetReply } from "../core/lineup-order";
import type { RememberedLeague } from "./espn-background-state";
import { type Sent, sendLineup, type WriteFetch } from "./espn-write";
import { isMade, planChange } from "./lineup-write";

export const RUN_TIMEOUT_MS = 20_000;
/** When ESPN is read again after the change, ms after the read before it. */
export const LOOKS_MS = [0, 1500, 4000];

type Answer = { status: number; json(): Promise<unknown> };
type Server = { ok: true; url: string; token: string } | { ok: false; problem: string };

export interface RunDeps {
  readonly server: () => Promise<Server>;
  /** Chrome lets the extension read and change ESPN lineups. */
  readonly allowed: () => Promise<boolean>;
  /** The leagues opened on ESPN here, with the person's own team as the page's sign-in told. */
  readonly leagues: () => Promise<readonly RememberedLeague[]>;
  readonly serverFetch: (url: string, init: RequestInit) => Promise<Answer>;
  readonly espnRead: (url: string, init: RequestInit) => Promise<Answer>;
  readonly espnWrite: WriteFetch;
  /** Before each request: keeps Chrome from stopping the worker halfway. */
  readonly progress: () => Promise<void>;
  /** After the last one. */
  readonly rest: () => Promise<void>;
  readonly wait: (ms: number) => Promise<void>;
  /** Send the league to the server again, so the page shows it as it is now. */
  readonly refresh: (league: RememberedLeague) => Promise<unknown>;
}

const STATES = ["waiting", "sending", "done", "refused", "unknown"];

function orderOf(body: unknown, leagueId: string, id: string): OrderOut | null {
  if (!isRecord(body) || body.id !== id || body.leagueId !== leagueId) return null;
  const numbers = [body.season, body.week, body.teamId];
  if (!numbers.every(Number.isInteger) || !STATES.includes(body.state as string)) return null;
  const rows = (value: unknown, names: readonly string[]): boolean =>
    Array.isArray(value) &&
    value.every((row) => isRecord(row) && names.every((n) => Number.isInteger(row[n])));
  if (!rows(body.moves, ["playerId", "fromSlot", "toSlot"])) return null;
  return rows(body.before, ["playerId", "slot"]) ? (body as unknown as OrderOut) : null;
}

const refused = (reason: OrderReason): SetReply => ({ state: "refused", reason });

/** What the server's no means: signed out here; used or too old; off, not agreed to, or another
 * account's, which the page finds out (espn-set.ts); or anything else, such as being busy. */
function noLeave(status: number): SetReply {
  if (status === 401) return { state: "signed-out" };
  if (status === 409) return refused("late");
  return refused(status === 403 || status === 404 ? "off" : "no_leave");
}

/** Taken back, or signed out: nothing more is read or sent for this change. */
const isOver = (reply: SetReply): boolean =>
  reply.state === "signed-out" || reply.state === "not-allowed";

class Run {
  constructor(
    private readonly deps: RunDeps,
    private readonly server: { url: string; token: string },
    private readonly leagueId: string,
    private readonly id: string,
    private readonly taker: string | null,
  ) {}

  private async fetched(
    fetchFn: (url: string, init: RequestInit) => Promise<Answer>,
    url: string,
    init: RequestInit,
  ): Promise<{ status: number; body: unknown }> {
    await this.deps.progress();
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), RUN_TIMEOUT_MS);
    try {
      const reply = await fetchFn(url, { ...init, signal: controller.signal });
      return { status: reply.status, body: await reply.json().catch(() => null) };
    } catch {
      return { status: 0, body: null };
    } finally {
      clearTimeout(timer);
    }
  }

  private ask(tail: "" | "/start" | "/result", body?: object) {
    const { url, token } = this.server;
    const path = `/api/v1/espn/leagues/${this.leagueId}/lineup/orders/${this.id}${tail}`;
    return this.fetched(this.deps.serverFetch, `${url}${path}`, {
      method: tail === "" ? "GET" : "POST",
      headers: {
        "Content-Type": "application/json",
        ...(token === "" ? {} : { Authorization: `Bearer ${token}` }),
      },
      ...(tail === "" ? {} : { body: JSON.stringify({ ...body, ...this.held() }) }),
    });
  }

  private held(): { taker?: string } {
    return this.taker === null ? {} : { taker: this.taker };
  }

  private readTeam(order: OrderOut) {
    const url = leagueViewsUrl({ leagueId: order.leagueId, season: order.season });
    return this.fetched(this.deps.espnRead, url, {
      credentials: "include",
      cache: "no-store",
      headers: {},
    });
  }

  private async tell(reply: SetReply): Promise<SetReply> {
    if (reply.state === "done" || reply.state === "refused" || reply.state === "unknown") {
      const reason = reply.state === "done" ? {} : { reason: reply.reason };
      await this.ask("/result", { outcome: reply.state, ...reason });
    }
    return reply;
  }

  async go(): Promise<SetReply> {
    const got = await this.ask("");
    if (got.status !== 200) return noLeave(got.status);
    const order = orderOf(got.body, this.leagueId, this.id);
    if (order === null || order.state !== "waiting") return refused("late");
    const league = (await this.deps.leagues()).find((l) => l.leagueId === order.leagueId);
    if (league === undefined || league.teamId !== order.teamId || league.season !== order.season)
      return this.tell(refused("not_yours"));
    const reply = await this.tell(await this.change(order));
    if (isOver(reply)) return reply;
    // The page's next look must not find the team as it was before.
    await this.deps.refresh(league).catch(() => undefined);
    return reply;
  }

  /** Whether the person signed out, signed in elsewhere or took the box back since this
   * change began. */
  private async takenBack(): Promise<SetReply | null> {
    const now = await this.deps.server();
    const same = now.ok && now.url === this.server.url && now.token === this.server.token;
    if (!same) return { state: "signed-out" };
    return (await this.deps.allowed()) ? null : { state: "not-allowed" };
  }

  private async change(order: OrderOut): Promise<SetReply> {
    const read = await this.readTeam(order);
    if (read.status === 401 || read.status === 403) return refused("signed_out");
    if (read.status !== 200) return refused("no_answer");
    const plan = planChange(order, read.body);
    if ("refused" in plan) return refused(plan.refused);
    const before = await this.takenBack();
    if (before !== null) return before;
    const leave = await this.ask("/start");
    // Nothing was sent to ESPN, also when the server's yes got lost on the way.
    if (leave.status !== 200) return noLeave(leave.status);
    await this.deps.progress();
    // Once more, as the last thing before the change is sent.
    const now = await this.takenBack();
    if (now !== null) return now;
    return this.outcome(order, await sendLineup(plan.change, this.deps.espnWrite));
  }

  private async outcome(order: OrderOut, sent: Sent): Promise<SetReply> {
    if (sent !== "taken" && sent !== "no_answer") return refused(sent);
    for (const ms of LOOKS_MS) {
      await this.deps.wait(ms);
      const read = await this.readTeam(order);
      if (read.status === 200 && isMade(order, read.body)) return { state: "done" };
    }
    return { state: "unknown", reason: sent === "taken" ? "not_shown" : "no_answer" };
  }
}

/** One change at a time. The same order asked for twice (a double tap, two tabs) is one run
 * with one answer. */
export class LineupRuns {
  private going: { readonly key: string; readonly reply: Promise<SetReply> } | null = null;

  constructor(private readonly deps: RunDeps) {}

  get busy(): boolean {
    return this.going !== null;
  }

  set(leagueId: string, order: string, taker: string | null = null): Promise<SetReply> {
    const key = `${leagueId}/${order}`;
    if (this.going !== null) {
      return this.going.key === key ? this.going.reply : Promise.resolve({ state: "busy" });
    }
    const reply = this.run(leagueId, order, taker).finally(async () => {
      this.going = null;
      await this.deps.rest().catch(() => undefined);
    });
    this.going = { key, reply };
    return reply;
  }

  private async run(leagueId: string, order: string, taker: string | null): Promise<SetReply> {
    const server = await this.deps.server();
    if (!server.ok || server.token === "") return { state: "signed-out" };
    if (!(await this.deps.allowed())) return { state: "not-allowed" };
    return new Run(this.deps, server, leagueId, order, taker).go();
  }
}
