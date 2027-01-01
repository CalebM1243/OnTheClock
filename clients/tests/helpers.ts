import type { SocketLike, Timers } from "../src/core/channel";
import { reduce, EMPTY_STATE, type DraftState } from "../src/core/state";
import { demoMessages, type DemoOptions } from "../src/demo/scenario";

/** A clock and timers the test moves by hand. */
export class FakeTimers implements Timers {
  time = 0;
  /** How long the phone slept: the wall clock went on, these timers did not. */
  asleep = 0;
  private next = 1;
  private readonly pending = new Map<number, { at: number; callback: () => void }>();

  set(callback: () => void, ms: number): unknown {
    const id = this.next++;
    this.pending.set(id, { at: this.time + ms, callback });
    return id;
  }

  clear(handle: unknown): void {
    this.pending.delete(handle as number);
  }

  now(): number {
    return this.time;
  }

  wall(): number {
    return this.time + this.asleep;
  }

  get waiting(): number {
    return this.pending.size;
  }

  /** Move time on, running what falls due, in order. */
  advance(ms: number): void {
    const end = this.time + ms;
    for (let guard = 0; guard < 10_000; guard += 1) {
      let due: [number, { at: number; callback: () => void }] | undefined;
      for (const entry of this.pending) {
        if (entry[1].at <= end && (due === undefined || entry[1].at < due[1].at)) due = entry;
      }
      if (due === undefined) break;
      this.pending.delete(due[0]);
      this.time = due[1].at;
      due[1].callback();
    }
    this.time = end;
  }
}

/** A websocket the test plays the server for. */
export class FakeSocket implements SocketLike {
  onopen: ((event: unknown) => void) | null = null;
  onmessage: ((event: { data: unknown }) => void) | null = null;
  onclose: ((event: { code: number; reason: string }) => void) | null = null;
  onerror: ((event: unknown) => void) | null = null;
  readonly sent: string[] = [];
  closedWith: number | null = null;
  failSend = false;

  constructor(readonly url: string) {}

  send(data: string): void {
    if (this.failSend) throw new Error("not open");
    this.sent.push(data);
  }

  close(code?: number): void {
    this.closedWith = code ?? 1005;
  }

  // -- what the server does
  open(): void {
    this.onopen?.({});
  }

  say(message: unknown): void {
    this.onmessage?.({ data: typeof message === "string" ? message : JSON.stringify(message) });
  }

  drop(code: number, reason = ""): void {
    this.onclose?.({ code, reason });
  }
}

export const AT = "2027-08-28T18:00:00Z";
export const NOW = Date.parse(AT) + 38_000;

export function demo(
  options: Partial<DemoOptions> = {},
): Required<Pick<DemoOptions, "picksMade" | "slot" | "lastPickAt">> & DemoOptions {
  return { picksMade: 30, slot: 7, lastPickAt: AT, ...options };
}

/** The state after the three messages of one moment of the demo draft. */
export function demoState(
  options: Partial<DemoOptions> = {},
  from: DraftState = EMPTY_STATE,
): DraftState {
  let state = reduce(from, { kind: "status", status: { phase: "open" } });
  for (const message of demoMessages(demo(options)))
    state = reduce(state, { kind: "message", message });
  return state;
}

/** A plain object standing in for `chrome.storage.local`. */
export class FakeStorage {
  data: Record<string, unknown> = {};
  fail = false;

  get(keys: string[]): Promise<Record<string, unknown>> {
    if (this.fail) return Promise.reject(new Error("storage is gone"));
    return Promise.resolve(
      Object.fromEntries(
        keys.filter((key) => key in this.data).map((key) => [key, this.data[key]]),
      ),
    );
  }

  set(items: Record<string, unknown>): Promise<void> {
    if (this.fail) return Promise.reject(new Error("storage is gone"));
    Object.assign(this.data, structuredClone(items));
    return Promise.resolve();
  }
}

/** Let promise callbacks that are ready run. */
export async function settle(): Promise<void> {
  for (let i = 0; i < 40; i += 1) await Promise.resolve();
}

/** An option of an auction's value sheet: worth and price in dollars. */
export function auctionOption(id: string, worth: number, price: number, bidUpTo = worth) {
  return {
    playerId: `sleeper:${id}`,
    name: `Player ${id}`,
    position: "RB" as const,
    nflTeam: id === "a1" ? "KC" : null,
    points: 200,
    gain: worth,
    worth,
    price,
    bidUpTo,
    priceLow: null as number | null,
    priceHigh: null as number | null,
  };
}

/** The demo draft as an auction: every team has spent $60 of $200, and the person's
 * team (slot 7) gets a value sheet. ``sheet`` changes the sheet. */
export function auctionState(sheet: Record<string, unknown> = {}): DraftState {
  const base = demoState();
  const live = structuredClone(base.live!) as any;
  live.snapshot.context.settings.draftType = "auction";
  live.snapshot.context.settings.auctionBudget = 200;
  live.snapshot.onTheClock = null;
  for (const turn of live.snapshot.turns)
    Object.assign(turn, { nextPickNo: null, picksBefore: null });
  for (const team of live.snapshot.teams) {
    Object.assign(team, { budgetSpent: 60, budgetLeft: 140, maxBid: 128 });
  }
  const advice = structuredClone(base.advice!) as any;
  Object.assign(advice.advice, { onTheClock: false, pickNo: null, followingPickNo: null });
  Object.assign(advice.advice, { oddsEngineVersion: null });
  advice.advice.advice.options = [];
  advice.noOddsBecause = "an auction has no pick order to predict";
  advice.advice.auction = {
    budgetLeft: 112,
    spotsLeft: 13,
    maxBid: 100,
    othersMaxBid: 128,
    roomMoney: 900,
    dollarsPerPoint: 0.4,
    myDollarsPerPoint: 0.35,
    roomHeat: 1,
    pricesMissing: 0,
    options: [auctionOption("a1", 60, 48), auctionOption("a2", 30, 35), auctionOption("a3", 5, 1)],
    nominate: [auctionOption("a2", 30, 35)],
    ...sheet,
  };
  // An auction is never predicted.
  return { ...base, live, advice, report: null, noReport: "auction drafts are not predicted yet" };
}
