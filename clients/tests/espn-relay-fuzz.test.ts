/**
 * The ESPN relay under random sequences of what the server, the network, the room and
 * the settings can do, then a server that works again: whatever happened, the draft
 * room's lines must all reach a live feed, in order, and nothing may be left running
 * once the page goes. A relay stuck for good (a request or a body that never ends, a
 * stale answer that wins over a newer one) fails here.
 */
import { describe, expect, it } from "vitest";

import {
  EspnRelay,
  type CapturePort,
  type Reply,
  type WorkerToCapture,
} from "../src/extension/espn-relay";
import { FakeTimers, settle } from "./helpers";

function generator(seed: number): () => number {
  let state = seed;
  return () => (state = (state * 1103515245 + 12345) & 0x7fffffff) / 0x7fffffff;
}

const START = {
  kind: "espnStart",
  room: { leagueId: "77", season: "2027", teamId: 4 },
  league: { id: 77 },
  players: [],
  history: [],
};

class Port implements CapturePort {
  readonly told: WorkerToCapture[] = [];
  postMessage(message: WorkerToCapture): void {
    this.told.push(message);
  }
  disconnect(): void {}
}

interface Call {
  readonly url: string;
  readonly body: { lines?: string[]; writeKey?: string };
  settled: boolean;
  answer(
    status: number,
    body?: unknown,
    slowBody?: boolean,
    headers?: Record<string, string>,
  ): void;
  fail(): void;
}

function feedId(n: number): string {
  return `espn-${n.toString(16).padStart(32, "0")}`;
}

async function run(seed: number, steps: number): Promise<void> {
  const random = generator(seed);
  const pick = <T>(items: readonly T[]): T => items[Math.floor(random() * items.length)] as T;
  const timers = new FakeTimers();
  const calls: Call[] = [];
  /** The lines each feed took (answered 200), in the order sent. */
  const delivered = new Map<string, string[]>();
  let feeds = 0;
  let unreachable = false;
  let healthy = false;
  const relay = new EspnRelay({
    loadSettings: () =>
      !healthy && random() < 0.03
        ? Promise.reject(new Error("storage"))
        : Promise.resolve({ serverUrl: "https://otc.example.test", token: "t".repeat(40) }),
    fetch: (url, init) =>
      new Promise<Reply>((resolve, reject) => {
        const call: Call = {
          url,
          body: JSON.parse(init.body) as Call["body"],
          settled: false,
          answer: (status, body, slowBody = false, headers = {}) => {
            call.settled = true;
            const id = /feeds\/(espn-[0-9a-f]{32})\/frames$/.exec(url)?.[1];
            if (id !== undefined && status === 200)
              delivered.set(id, [...(delivered.get(id) ?? []), ...(call.body.lines ?? [])]);
            resolve({
              status,
              headers: { get: (name) => headers[name] ?? null },
              json: () =>
                slowBody ? new Promise<unknown>(() => undefined) : Promise.resolve(body),
            });
          },
          fail: () => {
            call.settled = true;
            reject(new Error("network"));
          },
        };
        init.signal.addEventListener("abort", () => call.fail());
        if (unreachable) call.fail();
        calls.push(call);
      }),
    timers,
    maxFailures: 4,
    giveUpSeconds: 300,
  });
  const port = new Port();
  relay.connected(port);
  relay.received(port, START);
  const sent: string[] = [];
  let next = 0;
  const open = (): Call[] => calls.filter((c) => !c.settled);
  const randomAnswer = (call: Call): void => {
    const roll = random();
    if (roll < 0.15) return void call.fail();
    if (call.url.endsWith("/feeds")) {
      if (roll < 0.55) {
        feeds += 1;
        return void call.answer(
          201,
          { feedId: feedId(feeds), writeKey: "k".repeat(43) },
          random() < 0.1,
        );
      }
      return void call.answer(pick([401, 422, 429, 500, 503]), { detail: "no" }, random() < 0.2, {
        "Retry-After": pick(["", "3", "soon"]),
      });
    }
    return void call.answer(roll < 0.7 ? 200 : pick([403, 404, 429, 500, 503]), {});
  };
  const actions: (() => void)[] = [
    () => {
      const lines = Array.from({ length: 1 + Math.floor(random() * 3) }, () => `CLOCK ${next++}`);
      sent.push(...lines);
      relay.received(port, { kind: "espnLines", lines });
    },
    () => {
      const call = pick(open());
      if (call !== undefined) randomAnswer(call);
    },
    () => relay.settingsChanged(),
    () => relay.received(port, START),
    () => {
      unreachable = !unreachable;
    },
    () => timers.advance(Math.floor(random() * 20_000)),
    () => timers.advance(Math.floor(random() * 1_000)),
  ];
  for (let step = 0; step < steps; step += 1) {
    pick(actions)();
    await settle();
  }

  // The server works again from here on. A page that was told it gave up for good is
  // started again (the person saves their settings); any other must find its own way.
  unreachable = false;
  healthy = true;
  const last = port.told.at(-1);
  if (last?.kind === "espnProblem" && last.fatal) relay.settingsChanged();
  for (let round = 0; round < 200; round += 1) {
    await settle();
    for (const call of open()) {
      if (call.url.endsWith("/feeds")) {
        feeds += 1;
        call.answer(201, { feedId: feedId(feeds), writeKey: "k".repeat(43) });
      } else {
        call.answer(200, {});
      }
    }
    await settle();
    timers.advance(1_000);
  }
  const where = `seed ${seed}`;
  const fed = port.told.filter((m) => m.kind === "espnFeed").at(-1);
  expect(fed, `${where}: no feed after the server came back`).toBeDefined();
  const id = fed?.kind === "espnFeed" ? fed.feedId : "";
  // Each line once, in order, on the feed the page was last told of.
  expect(delivered.get(id), where).toEqual(sent);
  // Nothing after it says the capture has ended. (A passing "trying again" may stay
  // the last word: the page only shows problems while it has no feed.)
  const after = port.told.slice(port.told.lastIndexOf(fed!) + 1);
  expect(
    after.filter((m) => m.kind !== "espnProblem" || m.fatal),
    where,
  ).toEqual([]);
  relay.disconnected(port);
  await settle(); // the goodbye to the server starts a moment later
  for (const call of open()) call.fail();
  await settle();
  expect(timers.waiting, `${where}: a timer outlived the page`).toBe(0);
}

describe("EspnRelay under random events", () => {
  it.each(Array.from({ length: 300 }, (_, i) => i + 1))(
    "delivers every line in the end (seed %i)",
    async (seed) => {
      await run(seed, 150);
    },
  );
});
