/**
 * Draft-night gaps in the live channel to the server (reconnecting, hints, giving up),
 * found by breaking the code on purpose: each test fails if the named rule is changed.
 * What they guard is a panel that shows "Live" on a dead connection, retries too slowly
 * on the clock, or hammers a server that is down.
 */
import { describe, expect, it } from "vitest";

import {
  ChannelClient,
  HINT_MIN_MS,
  QUIET_MIN_MS,
  RETRY_MIN_MS,
  channelUrl,
  quietFor,
  type ChannelOptions,
  type ChannelStatus,
} from "../src/core/channel";
import type { ChannelMessage } from "../src/core/messages";
import { demoMessages } from "../src/demo/scenario";
import { FakeSocket, FakeTimers, demo } from "./helpers";

const [beatingLive] = demoMessages(demo());
const { beatSeconds: _beat, ...liveNoBeat } = beatingLive;
const { takesHints: _hints, ...liveNoHints } = liveNoBeat as ChannelMessage & {
  takesHints?: boolean;
};

class Rig {
  readonly timers = new FakeTimers();
  readonly sockets: FakeSocket[] = [];
  readonly statuses: ChannelStatus[] = [];
  readonly messages: ChannelMessage[] = [];
  readonly client: ChannelClient;

  constructor(extra: Partial<ChannelOptions> = {}) {
    this.client = new ChannelClient({
      baseUrl: "http://127.0.0.1:8000",
      draftId: "123",
      hello: { token: "secret", slot: 7, advice: true },
      onStatus: (status) => this.statuses.push(status),
      onMessage: (message) => this.messages.push(message),
      createSocket: (url) => {
        const socket = new FakeSocket(url);
        this.sockets.push(socket);
        return socket;
      },
      timers: this.timers,
      random: () => 0.5, // jitter factor exactly 1
      connectSeconds: 100_000, // the connect timeout never gets in the way here
      ...extra,
    });
  }

  get socket(): FakeSocket {
    const last = this.sockets.at(-1);
    if (last === undefined) throw new Error("no socket");
    return last;
  }

  get status(): ChannelStatus {
    return this.client.status;
  }

  /** Open a connection that is heard from. */
  up(message: ChannelMessage = liveNoBeat): void {
    this.socket.open();
    this.socket.say(message);
  }

  /** The wait of the last "waiting" status. */
  get wait(): number {
    const status = this.status;
    if (status.phase !== "waiting") throw new Error(`not waiting: ${status.phase}`);
    return status.retryInMs;
  }

  /** Drop the connection that is being tried, then let its wait pass. */
  failAndWait(code = 1006): number {
    this.socket.drop(code);
    const wait = this.wait;
    this.timers.advance(wait);
    return wait;
  }
}

describe("the server address", () => {
  it("refuses a name or a password in it, each alone", () => {
    expect(() => channelUrl("https://user@server.test", "123")).toThrow(RangeError);
    expect(() => channelUrl("https://:pass@server.test", "123")).toThrow(RangeError);
    expect(channelUrl("https://server.test", "123")).toBe(
      "wss://server.test/api/v1/sleeper/drafts/123/channel",
    );
  });
});

describe("the limits that may be set", () => {
  const make = (extra: Partial<ChannelOptions>) => () => new Rig(extra);

  it("takes the least values that make sense and refuses less", () => {
    expect(make({ maxFailures: 1 })).not.toThrow();
    expect(make({ stableSeconds: 0 })).not.toThrow();
    expect(make({ giveUpSeconds: 0 })).not.toThrow();
    expect(make({ connectSeconds: 0.001 })).not.toThrow();
    expect(make({ maxFailures: 0 })).toThrow(RangeError);
    expect(make({ stableSeconds: -1 })).toThrow(RangeError);
    expect(make({ giveUpSeconds: -1 })).toThrow(RangeError);
    expect(make({ connectSeconds: 0 })).toThrow(RangeError);
  });
});

describe("how long the silence may last", () => {
  it("is three beats, at least 15 s, with a beat believed to 60 s", () => {
    expect(quietFor(2)).toBe(QUIET_MIN_MS);
    expect(quietFor(5)).toBe(15_000);
    expect(quietFor(6)).toBe(18_000);
    expect(quietFor(10)).toBe(30_000);
    expect(quietFor(60)).toBe(180_000);
    expect(quietFor(600)).toBe(180_000);
    expect(quietFor(0)).toBeNull();
    expect(quietFor(-5)).toBeNull();
    expect(quietFor("5")).toBeNull();
    expect(quietFor(undefined)).toBeNull();
    expect(quietFor(Number.NaN)).toBeNull();
  });

  it("drops a connection that goes quiet for exactly the allowed time", () => {
    const rig = new Rig();
    rig.client.start();
    rig.up(beatingLive); // beats every 5 s: 15 s of silence
    rig.timers.advance(14_999);
    expect(rig.status.phase).toBe("open");
    rig.timers.advance(1);
    expect(rig.status.phase).toBe("waiting");
  });

  it("is kept open by a beat, and a beat does not undo what the board said", () => {
    const rig = new Rig();
    rig.client.start();
    rig.up(beatingLive);
    for (let i = 0; i < 5; i += 1) {
      rig.timers.advance(14_000);
      rig.socket.say({ type: "beat" });
    }
    expect(rig.status.phase).toBe("open");
    // The board said hints are taken; a beat after it does not take that back.
    rig.timers.advance(2 * HINT_MIN_MS);
    expect(rig.client.pickSeen()).toBe(true);
    rig.timers.advance(15_000);
    expect(rig.status.phase).not.toBe("open"); // silence ends it in the end
  });
});

describe("hints about a pick", () => {
  it("are sent only on an open channel to a server that takes them", () => {
    const rig = new Rig();
    expect(rig.client.pickSeen()).toBe(false); // nothing started
    rig.client.start();
    rig.socket.open();
    expect(rig.client.pickSeen()).toBe(false); // connecting
    rig.socket.say(liveNoHints);
    expect(rig.status.phase).toBe("open");
    expect(rig.client.pickSeen()).toBe(false); // an older server
    expect(rig.socket.sent.filter((s) => s.includes("pickSeen"))).toEqual([]);
  });

  it("are sent at most once a second, and again at exactly a second", () => {
    const rig = new Rig();
    rig.client.start();
    rig.up(beatingLive);
    expect(rig.client.pickSeen()).toBe(true);
    rig.timers.advance(HINT_MIN_MS - 1);
    expect(rig.client.pickSeen()).toBe(false);
    rig.timers.advance(1);
    expect(rig.client.pickSeen()).toBe(true);
    expect(rig.socket.sent.filter((s) => s.includes("pickSeen"))).toHaveLength(2);
  });

  it("are not counted as sent when the socket refuses them", () => {
    const rig = new Rig();
    rig.client.start();
    rig.up(beatingLive);
    rig.socket.failSend = true;
    expect(rig.client.pickSeen()).toBe(false);
    rig.socket.failSend = false;
    expect(rig.client.pickSeen()).toBe(true); // no wait for a hint that never left
  });

  it("are not carried to the next connection's server", () => {
    const rig = new Rig();
    rig.client.start();
    rig.up(beatingLive);
    rig.socket.drop(1006);
    rig.timers.advance(rig.wait);
    rig.socket.open();
    rig.socket.say({ ...beatingLive, takesHints: false });
    expect(rig.client.pickSeen()).toBe(false);
  });
});

describe("the network coming back or going", () => {
  it("online() starts a waiting retry at once, and a gave-up one, and nothing else", () => {
    const rig = new Rig({ maxFailures: 1, giveUpSeconds: 0 });
    rig.client.start();
    rig.socket.drop(1006); // gives up at once
    expect(rig.status).toMatchObject({ phase: "stopped", reason: "gaveUp" });
    rig.timers.advance(RETRY_MIN_MS);
    rig.client.online();
    expect(rig.status.phase).toBe("connecting");
    expect(rig.sockets).toHaveLength(2);

    const done = new Rig();
    done.client.start();
    done.up();
    done.socket.drop(1000); // the draft is over
    expect(done.status).toMatchObject({ phase: "stopped", reason: "finished" });
    done.timers.advance(RETRY_MIN_MS * 2);
    done.client.online();
    expect(done.sockets).toHaveLength(1);
    expect(done.status).toMatchObject({ phase: "stopped", reason: "finished" });

    const open = new Rig();
    open.client.start();
    open.up();
    open.client.online();
    expect(open.sockets).toHaveLength(1);
    expect(open.status.phase).toBe("open");
  });

  it("online() while waiting tries now, and the old wait does not try a second time", () => {
    const rig = new Rig();
    rig.client.start();
    rig.socket.drop(1006);
    expect(rig.status.phase).toBe("waiting");
    rig.client.online();
    expect(rig.sockets).toHaveLength(2);
    rig.timers.advance(60_000);
    expect(rig.sockets).toHaveLength(2);
  });

  it("offline() goes to waiting from open and from connecting, and does nothing when stopped", () => {
    const connecting = new Rig();
    connecting.client.start();
    connecting.client.offline();
    expect(connecting.status).toMatchObject({ phase: "waiting", code: 1006 });
    connecting.client.offline(); // already waiting: no second wait
    expect(connecting.statuses.filter((s) => s.phase === "waiting")).toHaveLength(1);

    const open = new Rig();
    open.client.start();
    open.up();
    open.client.offline();
    expect(open.status.phase).toBe("waiting");
    expect(open.socket.closedWith).toBe(1000);

    const stopped = new Rig();
    stopped.client.start();
    stopped.client.stop();
    stopped.client.offline();
    expect(stopped.status).toMatchObject({ phase: "stopped", reason: "stopped" });
  });

  it("retry() is acted on once in 3 s, and again at exactly 3 s", () => {
    const rig = new Rig();
    rig.client.start();
    rig.client.retry();
    const n = rig.sockets.length;
    rig.timers.advance(RETRY_MIN_MS - 1);
    rig.client.retry();
    expect(rig.sockets).toHaveLength(n);
    rig.timers.advance(1);
    rig.client.retry();
    expect(rig.sockets).toHaveLength(n + 1);
  });
});

describe("how long the next try waits", () => {
  it("is 2 s for a restart, however many times in a row, and a minute when told to slow down", () => {
    const rig = new Rig();
    rig.client.start();
    for (let i = 0; i < 4; i += 1) expect(rig.failAndWait(1012)).toBe(2_000);
    expect(rig.failAndWait(4429)).toBe(60_000);
    expect(rig.failAndWait(1001)).toBe(2_000);
    expect(rig.failAndWait(4000)).toBe(2_000);
  });

  it("doubles from 1 s and, early in the trouble, stays at 5 s", () => {
    const rig = new Rig();
    rig.client.start();
    const waits = Array.from({ length: 6 }, () => rig.failAndWait());
    expect(waits).toEqual([1_000, 2_000, 4_000, 5_000, 5_000, 5_000]);
  });

  it("stays at 30 s at most once the trouble is old, and a draft that can't be read is never quick", () => {
    const quick = new Rig();
    quick.client.start();
    quick.failAndWait();
    quick.failAndWait();
    quick.failAndWait();
    // The trouble began at 0; on 3 minutes less 1 ms the cap is still 5 s ...
    quick.timers.advance(3 * 60_000 - 1 - quick.timers.now());
    quick.socket.drop(1006);
    expect(quick.wait).toBe(5_000);

    const old = new Rig();
    old.client.start();
    old.failAndWait();
    old.failAndWait();
    old.failAndWait();
    // ... and at exactly 3 minutes it is the long one: 8 s for the fourth failure.
    old.timers.advance(3 * 60_000 - old.timers.now());
    old.socket.drop(1006);
    expect(old.wait).toBe(8_000);

    const unreadable = new Rig();
    unreadable.client.start();
    const waits = Array.from({ length: 7 }, () => unreadable.failAndWait(4503));
    expect(waits).toEqual([1_000, 2_000, 4_000, 8_000, 16_000, 30_000, 30_000]);
  });

  it("starts the count over after a connection that held 30 s, not one that held 29.999 s", () => {
    const held = new Rig();
    held.client.start();
    held.failAndWait();
    held.failAndWait();
    held.up();
    held.timers.advance(30_000);
    held.socket.drop(1006);
    expect(held.status).toMatchObject({ phase: "waiting", attempt: 1 });
    expect(held.wait).toBe(2_000); // at once-ish, but never faster than 2 s

    const brief = new Rig();
    brief.client.start();
    brief.failAndWait();
    brief.failAndWait();
    brief.up();
    brief.timers.advance(29_999);
    brief.socket.drop(1006);
    expect(brief.status).toMatchObject({ phase: "waiting", attempt: 4 });
  });

  it("clamps the jitter to 75% to 125% of the wait", () => {
    const low = new Rig({ random: () => -3 });
    low.client.start();
    low.socket.drop(4503);
    expect(low.wait).toBe(750);
    const high = new Rig({ random: () => 9 });
    high.client.start();
    high.socket.drop(4503);
    expect(high.wait).toBe(1_250);
  });
});

describe("giving up", () => {
  it("needs both 12 failed tries in a row and 30 minutes of trouble, by default", () => {
    const rig = new Rig();
    rig.client.start();
    // 12 failures in the first minute: not given up, the trouble is young.
    for (let i = 0; i < 12; i += 1) rig.failAndWait();
    expect(rig.status.phase).not.toBe("stopped");
    // Sit in trouble until 1 ms before 30 minutes, then fail again: still trying.
    rig.timers.advance(30 * 60_000 - 1 - rig.timers.now());
    rig.socket.drop(1006);
    expect(rig.status.phase).toBe("waiting");
    rig.timers.advance(rig.wait);
    // Past 30 minutes of trouble: it gives up.
    rig.socket.drop(1006);
    expect(rig.status).toMatchObject({ phase: "stopped", reason: "gaveUp" });
  });

  it("does not give up on old trouble with too few tries", () => {
    const rig = new Rig({ maxFailures: 3, giveUpSeconds: 100 });
    rig.client.start();
    rig.socket.drop(1006); // failure 1 at time 0
    rig.timers.advance(10_000_000); // the wait ran out long ago
    rig.socket.drop(1006); // failure 2: old trouble, too few tries
    expect(rig.status.phase).toBe("waiting");
    rig.timers.advance(rig.wait);
    rig.socket.drop(1006); // failure 3, and the trouble is old: now
    expect(rig.status).toMatchObject({ phase: "stopped", reason: "gaveUp" });
  });

  it("does not give up on many tries when the trouble is young", () => {
    const rig = new Rig({ maxFailures: 2, giveUpSeconds: 600 });
    rig.client.start();
    for (let i = 0; i < 6; i += 1) rig.failAndWait();
    expect(rig.status.phase).toBe("connecting");
  });

  it("a connection that held in between clears the trouble", () => {
    const rig = new Rig({ maxFailures: 2, giveUpSeconds: 100 });
    rig.client.start();
    rig.failAndWait();
    rig.up();
    rig.timers.advance(31_000);
    rig.socket.drop(1006); // held: not trouble
    rig.timers.advance(rig.wait);
    rig.timers.advance(200_000); // a long wait that is not trouble ...
    rig.socket.drop(1006); // ... one failed try: young trouble
    expect(rig.status.phase).toBe("waiting");
  });

  it("gives up with the reason the last close gave", () => {
    const rig = new Rig({ maxFailures: 1, giveUpSeconds: 0 });
    rig.client.start();
    rig.socket.drop(1006, "the road is out");
    expect(rig.status).toMatchObject({
      phase: "stopped",
      reason: "gaveUp",
      detail: "the road is out",
    });
  });
});

describe("what a close can say", () => {
  it("reads a close with no number as a dropped network, and cuts a long reason to 200", () => {
    const rig = new Rig();
    rig.client.start();
    const close = rig.socket.onclose;
    close?.({ code: undefined as unknown as number, reason: "x".repeat(300) });
    expect(rig.status).toMatchObject({ phase: "waiting", code: 1006 });
    expect((rig.status as { why: string }).why).toHaveLength(200);

    const other = new Rig();
    other.client.start();
    other.socket.onclose?.({ code: 1006, reason: 7 as unknown as string });
    expect((other.status as { why: string }).why).toBe("");
  });

  it("goes to waiting when the hello cannot be sent", () => {
    const rig = new Rig();
    rig.client.start();
    rig.socket.failSend = true;
    rig.socket.open();
    expect(rig.status).toMatchObject({ phase: "waiting", why: "the connection dropped" });
    expect(rig.socket.closedWith).toBe(1000);
    rig.timers.advance(rig.wait);
    expect(rig.sockets).toHaveLength(2);
  });

  it("goes to waiting when no socket can be made, saying why", () => {
    const rig = new Rig({
      createSocket: () => {
        throw new Error("blocked by the browser");
      },
    });
    rig.client.start();
    expect(rig.status).toMatchObject({ phase: "waiting", why: "blocked by the browser" });
    const odd = new Rig({
      createSocket: () => {
        throw "not an error object"; // eslint-disable-line @typescript-eslint/only-throw-error
      },
    });
    odd.client.start();
    expect(odd.status).toMatchObject({ phase: "waiting", why: "could not connect" });
  });

  it("calls a server that never answers gone after the connect time, and not before", () => {
    const rig = new Rig({ connectSeconds: 10 });
    rig.client.start();
    rig.timers.advance(9_999);
    expect(rig.status.phase).toBe("connecting");
    rig.timers.advance(1);
    expect(rig.status).toMatchObject({ phase: "waiting", why: "the server did not answer" });
  });

  it("the first answer ends the connect time, so a quiet board is not dropped for it", () => {
    const rig = new Rig({ connectSeconds: 10 });
    rig.client.start();
    rig.up();
    rig.timers.advance(60_000);
    expect(rig.status.phase).toBe("open");
  });
});

describe("a socket that was let go of", () => {
  it("is not heard from again, whatever its old handlers do", () => {
    const rig = new Rig({ connectSeconds: 10 });
    rig.client.start();
    const old = rig.socket;
    const { onopen, onmessage, onclose } = old;
    rig.timers.advance(RETRY_MIN_MS);
    rig.client.retry(); // lets go of the first socket, makes a second
    expect(rig.sockets).toHaveLength(2);
    const before = rig.statuses.length;
    onopen?.({});
    onmessage?.({ data: JSON.stringify(liveNoBeat) });
    onclose?.({ code: 1006, reason: "late" });
    expect(old.sent).toEqual([]); // no hello on a socket that was let go
    expect(rig.messages).toEqual([]);
    expect(rig.statuses).toHaveLength(before);
    expect(rig.status.phase).toBe("connecting");
    // The second one is the one that counts.
    rig.up();
    expect(rig.status.phase).toBe("open");
    expect(rig.messages).toHaveLength(1);
  });

  it("a quiet timer left from it does not end the new connection", () => {
    const rig = new Rig();
    rig.client.start();
    rig.up(beatingLive);
    rig.timers.advance(RETRY_MIN_MS);
    rig.client.retry();
    rig.up(liveNoBeat);
    rig.timers.advance(10 * 60_000);
    expect(rig.status.phase).toBe("open");
  });
});
