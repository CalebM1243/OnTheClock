/**
 * The live channel under random sequences of what the server, the network, the person
 * and the browser can do, in any order: the invariants that keep a draft night safe
 * must hold after every step.
 *
 * - At most one socket is ever listened to, and every socket let go of is closed (or
 *   was closed by the server): no leaked connection holds the account's place.
 * - Stopped or idle: no socket, and no timer left running.
 * - Waiting: no socket, and exactly one timer (the next try).
 * - Connecting or open: exactly one socket, and at most two timers (the answer's
 *   deadline, or the silence watch).
 * - What the listener was last told is the status.
 * - Words from a socket it let go of change nothing.
 */
import { describe, expect, it } from "vitest";

import { ChannelClient, type ChannelStatus } from "../src/core/channel";
import { demoMessages } from "../src/demo/scenario";
import { FakeSocket, FakeTimers, demo } from "./helpers";

function generator(seed: number): () => number {
  let state = seed;
  return () => (state = (state * 1103515245 + 12345) & 0x7fffffff) / 0x7fffffff;
}

const CODES = [1000, 1001, 1006, 1008, 1011, 1012, 4000, 4400, 4401, 4404, 4408, 4429, 4503];

/** A socket and whether the server closed it (then the client need not). */
interface Made {
  readonly socket: FakeSocket;
  serverClosed: boolean;
}

function run(seed: number, steps: number): void {
  const random = generator(seed);
  const pick = <T>(items: readonly T[]): T => items[Math.floor(random() * items.length)] as T;
  const timers = new FakeTimers();
  const made: Made[] = [];
  let told: ChannelStatus | null = null;
  let messages = 0;
  const [live, ...rest] = demoMessages(demo());
  const client = new ChannelClient({
    baseUrl: "https://example.test",
    draftId: "123",
    hello: { token: "t", slot: 7, advice: true },
    timers,
    random,
    maxFailures: 4,
    giveUpSeconds: 120,
    stableSeconds: 5,
    createSocket: (url) => {
      if (random() < 0.05) throw new Error("blocked");
      const socket = new FakeSocket(url);
      made.push({ socket, serverClosed: false });
      return socket;
    },
    onStatus: (status) => {
      told = status;
    },
    onMessage: () => {
      messages += 1;
    },
  });
  const listened = (): Made[] => made.filter((m) => m.socket.onmessage !== null);
  const say = (m: Made): void => {
    const roll = random();
    if (roll < 0.3) m.socket.say({ ...live, beatSeconds: pick([undefined, 0, 1, 5, 120, -3]) });
    else if (roll < 0.5) m.socket.say({ type: "beat" });
    else if (roll < 0.7) m.socket.say(pick(rest));
    else m.socket.say(pick(["not json", "{}", '{"type":"nope"}', "[]", "null"]));
  };
  const actions: (() => void)[] = [
    () => client.start(),
    () => client.stop(),
    () => client.retry(),
    () => client.online(),
    () => client.pickSeen(),
    () => {
      const m = made.at(-1);
      if (m !== undefined) m.socket.open();
    },
    () => {
      const m = made.at(-1);
      if (m !== undefined) say(m);
    },
    () => {
      const m = made.at(-1);
      if (m === undefined) return;
      m.serverClosed = true;
      m.socket.drop(pick(CODES));
    },
    () => {
      // An old socket speaks up late: nothing may change.
      if (made.length < 2) return;
      const old = made[Math.floor(random() * (made.length - 1))]!;
      if (old.socket.onmessage !== null) return; // still the live one
      const before = { status: client.status, messages };
      say(old);
      old.socket.drop(pick(CODES));
      expect({ status: client.status, messages }).toEqual(before);
    },
    () => timers.advance(Math.floor(random() * 70_000)),
    () => timers.advance(Math.floor(random() * 2_000)),
  ];

  for (let step = 0; step < steps; step += 1) {
    pick(actions)();
    const where = `seed ${seed}, step ${step}`;
    const status = client.status;
    if (told !== null) expect(told, where).toBe(status);
    const open = listened();
    expect(open.length, where).toBeLessThanOrEqual(1);
    for (const m of made) {
      if (m.socket.onmessage === null && !m.serverClosed) {
        expect(m.socket.closedWith, `${where}: a socket let go of was left open`).not.toBeNull();
      }
    }
    switch (status.phase) {
      case "idle":
      case "stopped":
        expect(open, where).toHaveLength(0);
        expect(timers.waiting, `${where}: a timer outlived the channel`).toBe(0);
        break;
      case "waiting":
        expect(open, where).toHaveLength(0);
        expect(timers.waiting, where).toBe(1);
        break;
      case "connecting":
      case "open":
        expect(open, where).toHaveLength(1);
        expect(open[0], where).toBe(made.at(-1));
        expect(timers.waiting, where).toBeLessThanOrEqual(2);
        break;
    }
  }
  client.stop();
  expect(listened()).toHaveLength(0);
  expect(timers.waiting).toBe(0);
}

describe("ChannelClient under random events", () => {
  it.each(Array.from({ length: 60 }, (_, i) => i + 1))("keeps its invariants (seed %i)", (seed) => {
    run(seed, 400);
  });
});
