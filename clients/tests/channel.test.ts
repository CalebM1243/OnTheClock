import { describe, expect, it } from "vitest";

import {
  ChannelClient,
  HINT_MIN_MS,
  PICK_SEEN,
  PAGE_HIDDEN,
  PAGE_SHOWN,
  LOOK_LATE_MS,
  LOOK_MIN_MS,
  QUIET_MIN_MS,
  RETRY_MIN_MS,
  channelUrl,
  planFor,
  quietFor,
  type ChannelStatus,
} from "../src/core/channel";
import type { ChannelMessage } from "../src/core/messages";
import { demoMessages } from "../src/demo/scenario";
import { FakeSocket, FakeTimers, demo } from "./helpers";

const [beatingLive, availability] = demoMessages(demo());
/** The board without `beatSeconds`, so that the silence is not counted: most tests
 * here move the clock on by minutes while a connection is open and quiet. */
const { beatSeconds: _beat, ...live } = beatingLive;
/** The board from a server older than pick hints. */
const { takesHints: _hints, ...olderLive } = live as ChannelMessage & { takesHints?: boolean };

class Rig {
  readonly timers = new FakeTimers();
  readonly sockets: FakeSocket[] = [];
  readonly statuses: ChannelStatus[] = [];
  readonly messages: ChannelMessage[] = [];
  readonly problems: string[] = [];
  refuseToCreate = false;
  /** Runs inside each status call, as a listener that acts on what it hears would. */
  react: ((status: ChannelStatus) => void) | null = null;
  readonly client: ChannelClient;

  constructor(extra: { maxFailures?: number; giveUpSeconds?: number; random?: () => number } = {}) {
    this.client = new ChannelClient({
      baseUrl: "http://127.0.0.1:8000",
      draftId: "123",
      hello: { token: "secret", slot: 7, advice: true },
      onStatus: (status) => {
        this.statuses.push(status);
        this.react?.(status);
      },
      onMessage: (message) => this.messages.push(message),
      onProblem: (problem) => this.problems.push(problem),
      createSocket: (url) => {
        if (this.refuseToCreate) throw new Error("blocked");
        const socket = new FakeSocket(url);
        this.sockets.push(socket);
        return socket;
      },
      timers: this.timers,
      random: extra.random ?? (() => 0.5),
      ...(extra.maxFailures === undefined ? {} : { maxFailures: extra.maxFailures }),
      ...(extra.giveUpSeconds === undefined ? {} : { giveUpSeconds: extra.giveUpSeconds }),
    });
  }

  get socket(): FakeSocket {
    const socket = this.sockets.at(-1);
    if (socket === undefined) throw new Error("no socket yet");
    return socket;
  }

  get status(): ChannelStatus {
    return this.client.status;
  }

  /** Connect and hear the board. */
  up(): void {
    this.socket.open();
    this.socket.say(live);
  }
}

describe("channelUrl", () => {
  it("builds the websocket address", () => {
    expect(channelUrl("http://127.0.0.1:8000", "42")).toBe(
      "ws://127.0.0.1:8000/api/v1/sleeper/drafts/42/channel",
    );
    expect(channelUrl("https://example.test/", "42")).toBe(
      "wss://example.test/api/v1/sleeper/drafts/42/channel",
    );
    expect(channelUrl("https://example.test/otc//", "42")).toBe(
      "wss://example.test/otc/api/v1/sleeper/drafts/42/channel",
    );
  });

  it("routes an ESPN feed to its own channel", () => {
    const feed = `espn-${"ab12".repeat(8)}`;
    expect(channelUrl("https://example.test/", feed)).toBe(
      `wss://example.test/api/v1/espn/feeds/${feed}/channel`,
    );
  });

  it("routes a practice draft to its own channel", () => {
    const draft = `practice-${"ab12".repeat(8)}`;
    expect(channelUrl("https://example.test/", draft)).toBe(
      `wss://example.test/api/v1/practice/drafts/${draft}/channel`,
    );
  });

  it.each([
    ["http://x", `practice-${"AB12".repeat(8)}`],
    ["http://x", "practice-1"],
    ["http://x", "espn-123"],
    ["http://x", `espn-${"AB12".repeat(8)}`],
    ["http://x", `espn-${"ab12".repeat(8)}/../x`],
    ["http://x", "abc"],
    ["http://x", "1/../2"],
    ["http://x", ""],
    ["http://x", "1".repeat(26)],
    ["not a url", "1"],
    ["ftp://x", "1"],
    ["javascript:alert(1)", "1"],
    ["https://me:pw@x", "1"],
  ])("refuses %s with draft %s", (base, draft) => {
    expect(() => channelUrl(base, draft)).toThrow(RangeError);
  });
});

describe("planFor", () => {
  it("follows the server's table of close codes", () => {
    expect(planFor(1000)).toEqual({ kind: "stop", reason: "finished" });
    expect(planFor(4401)).toEqual({ kind: "stop", reason: "unauthorized" });
    expect(planFor(4404)).toEqual({ kind: "stop", reason: "notFound" });
    for (const code of [1008, 1009, 4400])
      expect(planFor(code)).toEqual({ kind: "stop", reason: "refused" });
    for (const code of [1001, 1012, 4000])
      expect(planFor(code)).toEqual({ kind: "retry", wait: "soon" });
    expect(planFor(4429)).toEqual({ kind: "retry", wait: "minute" });
    for (const code of [4503, 4408, 1006, 1011, 4999])
      expect(planFor(code)).toEqual({ kind: "retry", wait: "backoff" });
  });
});

describe("ChannelClient", () => {
  it("says hello once the socket opens and is open once the server speaks", () => {
    const rig = new Rig();
    expect(rig.status).toEqual({ phase: "idle" });
    rig.client.start();
    expect(rig.socket.url).toBe("ws://127.0.0.1:8000/api/v1/sleeper/drafts/123/channel");
    expect(rig.status).toEqual({ phase: "connecting", attempt: 1 });
    expect(rig.socket.sent).toEqual([]);
    rig.socket.open();
    expect(rig.socket.sent.map((text) => JSON.parse(text))).toEqual([
      { token: "secret", slot: 7, advice: true },
    ]);
    expect(rig.status.phase).toBe("connecting");
    rig.socket.say(live);
    rig.socket.say(availability);
    expect(rig.status).toEqual({ phase: "open" });
    expect(rig.messages).toEqual([live, availability]);
    expect(rig.socket.sent).toHaveLength(1); // after the hello the client never speaks
    expect(rig.timers.waiting).toBe(0);
  });

  it("sends a pick hint only to a server that takes them, and no faster than it takes them", () => {
    const rig = new Rig();
    expect(rig.client.pickSeen()).toBe(false); // not connected
    rig.timers.advance(5_000); // the page has been open a while
    rig.client.start();
    rig.socket.open();
    expect(rig.client.pickSeen()).toBe(false); // the server hasn't spoken yet
    rig.socket.say(olderLive); // says nothing about hints
    expect(rig.client.pickSeen()).toBe(false);
    rig.socket.say(live);
    expect(rig.client.pickSeen()).toBe(true);
    expect(rig.socket.sent.at(-1)).toBe(PICK_SEEN);
    expect(JSON.parse(PICK_SEEN)).toEqual({ kind: "pickSeen" });
    rig.timers.advance(HINT_MIN_MS - 1);
    expect(rig.client.pickSeen()).toBe(false);
    rig.timers.advance(1);
    expect(rig.client.pickSeen()).toBe(true);
    expect(rig.socket.sent.filter((text) => text === PICK_SEEN)).toHaveLength(2);
    rig.timers.advance(HINT_MIN_MS);
    rig.socket.failSend = true;
    expect(rig.client.pickSeen()).toBe(false);
  });

  it("asks a new connection's server again whether it takes hints", () => {
    const rig = new Rig();
    rig.client.start();
    rig.socket.open();
    rig.socket.say(live);
    rig.socket.drop(1012, "restart");
    while (rig.sockets.length < 2) rig.timers.advance(100);
    rig.socket.open();
    rig.socket.say(olderLive); // came back as an older server
    rig.timers.advance(HINT_MIN_MS);
    expect(rig.client.pickSeen()).toBe(false);
  });

  it("tells a server that asks whether the page is on the screen", () => {
    let state: DocumentVisibilityState = "hidden";
    Object.defineProperty(document, "visibilityState", { get: () => state, configurable: true });
    const change = (to: DocumentVisibilityState): void => {
      state = to;
      document.dispatchEvent(new Event("visibilitychange"));
    };
    try {
      const rig = new Rig();
      rig.client.start();
      rig.socket.open();
      rig.socket.say(live); // an older server: says nothing about it
      const said = (): string[] =>
        rig.socket.sent.filter((text) => text === PAGE_HIDDEN || text === PAGE_SHOWN);
      change("hidden");
      expect(said()).toEqual([]);
      rig.socket.say({ ...live, takesVisibility: true }); // the page is hidden already
      rig.socket.say({ ...live, takesVisibility: true });
      expect(said()).toEqual([PAGE_HIDDEN]);
      change("visible");
      change("hidden");
      expect(said()).toEqual([PAGE_HIDDEN, PAGE_SHOWN, PAGE_HIDDEN]);
      const first = rig.socket;
      first.failSend = true;
      change("visible"); // the close that follows is handled where it lands
      rig.client.stop();
      first.failSend = false;
      change("hidden");
      expect(said()).toHaveLength(3);
    } finally {
      Reflect.deleteProperty(document, "visibilityState");
    }
  });

  it("starting twice makes one connection", () => {
    const rig = new Rig();
    rig.client.start();
    rig.client.start();
    rig.up();
    rig.client.start();
    expect(rig.sockets).toHaveLength(1);
  });

  it("passes over messages it can't read without losing the connection", () => {
    const rig = new Rig();
    rig.client.start();
    rig.socket.open();
    rig.socket.say("{nonsense");
    rig.socket.say({ type: "brandNew" });
    expect(rig.status.phase).toBe("connecting");
    rig.socket.say(live);
    expect(rig.messages).toEqual([live]);
    expect(rig.problems).toEqual(["not JSON", 'ignored a message of unknown type "brandNew"']);
  });

  it("gives up on a socket that never opens, and tries again", () => {
    const rig = new Rig();
    rig.client.start();
    rig.timers.advance(9_999);
    expect(rig.status.phase).toBe("connecting");
    rig.timers.advance(1);
    expect(rig.socket.closedWith).toBe(1000);
    expect(rig.status).toMatchObject({
      phase: "waiting",
      attempt: 2,
      retryInMs: 1000,
      why: "the server did not answer",
    });
    rig.timers.advance(1000);
    expect(rig.sockets).toHaveLength(2);
    expect(rig.status).toEqual({ phase: "connecting", attempt: 2 });
  });

  it("gives up on a socket that opens but never answers the hello", () => {
    const rig = new Rig();
    rig.client.start();
    rig.socket.open();
    rig.timers.advance(10_000);
    expect(rig.status.phase).toBe("waiting");
  });

  it("waits longer after each failed try, up to 5 seconds in the first minutes of trouble", () => {
    const rig = new Rig({ maxFailures: 100 });
    rig.client.start();
    const waits: number[] = [];
    for (let i = 0; i < 8; i += 1) {
      rig.socket.drop(1006);
      const status = rig.status;
      if (status.phase !== "waiting") throw new Error("expected to wait");
      waits.push(status.retryInMs);
      rig.timers.advance(status.retryInMs);
    }
    expect(waits).toEqual([1000, 2000, 4000, 5000, 5000, 5000, 5000, 5000]);
  });

  it("never waits more than 6.25 s (5 s plus the jitter) in the first 3 minutes, then up to 37.5 s", () => {
    const rig = new Rig({ maxFailures: 1000, random: () => 1 }); // the longest jitter
    rig.client.start();
    const waits: { at: number; wait: number }[] = [];
    for (let i = 0; i < 60 && rig.timers.time < 600_000; i += 1) {
      rig.socket.drop(1006);
      const status = rig.status;
      if (status.phase !== "waiting") throw new Error("expected to wait");
      waits.push({ at: rig.timers.time, wait: status.retryInMs });
      rig.timers.advance(status.retryInMs);
    }
    const early = waits.filter((w) => w.at < 180_000);
    expect(early.length).toBeGreaterThan(20);
    expect(Math.max(...early.map((w) => w.wait))).toBe(6250);
    const late = waits.filter((w) => w.at >= 190_000);
    expect(late.length).toBeGreaterThan(5);
    expect(Math.max(...late.map((w) => w.wait))).toBe(37_500);
  });

  it("keeps the old pace for a server that is full (4429) and one that is restarting (1012)", () => {
    const rig = new Rig({ maxFailures: 100, random: () => 0.5 });
    rig.client.start();
    rig.socket.drop(4429);
    expect(rig.status).toMatchObject({ phase: "waiting", retryInMs: 60_000 });
    rig.timers.advance(60_000);
    rig.socket.drop(1012);
    expect(rig.status).toMatchObject({ phase: "waiting", retryInMs: 2_000 });
    rig.timers.advance(2_000);
  });

  it("keeps the ordinary back-off (1, 2, 4, 8, 16, 30 s) for 4503 even in the first minutes of trouble", () => {
    const rig = new Rig({ maxFailures: 100, random: () => 0.5 });
    rig.client.start();
    const waits: number[] = [];
    for (let i = 0; i < 6; i += 1) {
      rig.socket.drop(4503);
      const status = rig.status;
      if (status.phase !== "waiting") throw new Error("expected to wait");
      waits.push(status.retryInMs);
      rig.timers.advance(status.retryInMs);
    }
    expect(waits).toEqual([1000, 2000, 4000, 8000, 16000, 30000]);
  });

  it("spreads the waits so a room does not come back at once", () => {
    const early = new Rig({ random: () => 0 });
    const late = new Rig({ random: () => 0.999 });
    for (const rig of [early, late]) {
      rig.client.start();
      rig.socket.drop(1006);
    }
    expect(early.status).toMatchObject({ retryInMs: 750 });
    expect(late.status).toMatchObject({ retryInMs: 1250 });
  });

  it("stops after too many tries in a row, and starts over when asked", () => {
    const rig = new Rig({ maxFailures: 3, giveUpSeconds: 0 });
    rig.client.start();
    for (let i = 0; i < 3; i += 1) {
      rig.socket.drop(4503, "the draft can't be read right now");
      if (rig.status.phase === "waiting") rig.timers.advance(rig.status.retryInMs);
    }
    expect(rig.status).toEqual({
      phase: "stopped",
      reason: "gaveUp",
      detail: "the draft can't be read right now",
    });
    expect(rig.sockets).toHaveLength(3);
    expect(rig.timers.waiting).toBe(0);
    rig.timers.advance(3_600_000);
    expect(rig.sockets).toHaveLength(3); // and it stays stopped
    rig.client.retry();
    expect(rig.sockets).toHaveLength(4);
    expect(rig.status).toEqual({ phase: "connecting", attempt: 1 });
  });

  it("backs off from a server that answers and hangs up straight away, and gives up on it", () => {
    const rig = new Rig({ maxFailures: 4, giveUpSeconds: 0 });
    rig.client.start();
    const waits: number[] = [];
    for (let i = 0; i < 4; i += 1) {
      rig.up();
      rig.timers.advance(500);
      rig.socket.drop(4503);
      const status = rig.status;
      if (status.phase === "waiting") {
        waits.push(status.retryInMs);
        rig.timers.advance(status.retryInMs);
      }
    }
    expect(waits).toEqual([1000, 2000, 4000]);
    expect(rig.status).toMatchObject({ phase: "stopped", reason: "gaveUp" });
  });

  it("forgets earlier failures once a connection has held", () => {
    const rig = new Rig({ maxFailures: 3 });
    rig.client.start();
    rig.socket.drop(1006);
    rig.timers.advance(1000);
    rig.socket.drop(1006);
    rig.timers.advance(2000);
    rig.up();
    rig.timers.advance(30_000);
    rig.socket.drop(1006);
    expect(rig.status).toMatchObject({ phase: "waiting", attempt: 1, retryInMs: 2000 });
  });

  it.each([
    [1001, 2000],
    [1012, 2000],
    [4000, 2000],
    [4429, 60_000],
  ])("after close code %i it comes back in %i ms", (code, wait) => {
    const rig = new Rig();
    rig.client.start();
    rig.up();
    rig.timers.advance(60_000);
    rig.socket.drop(code, "why");
    expect(rig.status).toEqual({ phase: "waiting", attempt: 1, retryInMs: wait, why: "why", code });
    rig.timers.advance(wait);
    expect(rig.sockets).toHaveLength(2);
  });

  it.each([
    [1000, "finished"],
    [4401, "unauthorized"],
    [4404, "notFound"],
    [4400, "refused"],
    [1008, "refused"],
    [1009, "refused"],
  ] as const)("close code %i stops it for good (%s)", (code, reason) => {
    const rig = new Rig();
    rig.client.start();
    rig.up();
    rig.socket.drop(code, "said the server");
    expect(rig.status).toEqual({ phase: "stopped", reason, detail: "said the server" });
    rig.timers.advance(3_600_000);
    expect(rig.sockets).toHaveLength(1);
    expect(rig.timers.waiting).toBe(0);
  });

  it("cuts a long close reason and survives a close event without one", () => {
    const rig = new Rig();
    rig.client.start();
    rig.socket.onclose?.({ code: 4404, reason: "x".repeat(5000) });
    expect(rig.status.phase === "stopped" && rig.status.detail.length).toBe(200);
    const other = new Rig();
    other.client.start();
    other.socket.onclose?.({} as { code: number; reason: string });
    expect(other.status.phase).toBe("waiting");
  });

  it("treats a socket that can't be made, or a hello that can't be sent, as a failed try", () => {
    const rig = new Rig();
    rig.refuseToCreate = true;
    rig.client.start();
    expect(rig.status).toMatchObject({ phase: "waiting", why: "blocked" });
    rig.refuseToCreate = false;
    rig.timers.advance(1000);
    rig.socket.failSend = true;
    rig.socket.open();
    expect(rig.status).toMatchObject({ phase: "waiting", attempt: 3 });
  });

  it("stop() closes the socket, cancels the wait and silences the old socket", () => {
    const rig = new Rig();
    rig.client.stop(); // before start: nothing to do
    expect(rig.statuses).toEqual([]);
    rig.client.start();
    rig.up();
    const socket = rig.socket;
    rig.client.stop();
    expect(socket.closedWith).toBe(1000);
    expect(rig.status).toEqual({ phase: "stopped", reason: "stopped", detail: "" });
    expect(socket.onmessage).toBeNull();
    rig.client.start();
    rig.socket.drop(1006);
    rig.client.stop();
    expect(rig.timers.waiting).toBe(0);
    rig.timers.advance(120_000);
    expect(rig.sockets).toHaveLength(2);
  });

  // The extension stops a channel from inside its status call when the page that
  // call reports to has gone. Whatever the client was doing must then end there:
  // a socket made or a wait set after it would be a channel nobody can close.
  it("makes no socket when a listener stops it as a try begins", () => {
    const rig = new Rig();
    rig.react = (status) => {
      if (status.phase === "connecting") rig.client.stop();
    };
    rig.client.start();
    expect(rig.sockets).toHaveLength(0);
    expect(rig.status).toMatchObject({ phase: "stopped", reason: "stopped" });
    expect(rig.timers.waiting).toBe(0);
  });

  it("makes no socket when a listener stops it as a retry falls due", () => {
    const rig = new Rig();
    rig.client.start();
    rig.socket.drop(1006);
    rig.react = (status) => {
      if (status.phase === "connecting") rig.client.stop();
    };
    rig.timers.advance(600_000);
    expect(rig.sockets).toHaveLength(1);
    expect(rig.status).toMatchObject({ phase: "stopped", reason: "stopped" });
    expect(rig.timers.waiting).toBe(0);
  });

  it("sets no wait when a listener stops it as it starts waiting", () => {
    const rig = new Rig();
    rig.client.start();
    rig.react = (status) => {
      if (status.phase === "waiting") rig.client.stop();
    };
    rig.socket.drop(1006);
    expect(rig.timers.waiting).toBe(0);
    rig.timers.advance(600_000);
    expect(rig.sockets).toHaveLength(1);
    expect(rig.status).toMatchObject({ phase: "stopped", reason: "stopped" });
  });

  it("passes nothing on when a listener stops it as it opens", () => {
    const rig = new Rig();
    rig.client.start();
    rig.react = (status) => {
      if (status.phase === "open") rig.client.stop();
    };
    rig.up();
    expect(rig.messages).toEqual([]);
    expect(rig.socket.closedWith).toBe(1000);
    expect(rig.status).toMatchObject({ phase: "stopped", reason: "stopped" });
  });

  it("keeps one socket when a listener asks for a retry as a try begins", () => {
    const rig = new Rig();
    let asked = false;
    rig.react = (status) => {
      if (status.phase !== "connecting" || asked) return;
      asked = true;
      rig.client.retry();
    };
    rig.client.start();
    expect(rig.sockets).toHaveLength(1);
    rig.up();
    expect(rig.status).toEqual({ phase: "open" });
    expect(rig.messages).toEqual([live]);
  });

  it("retry() skips the wait", () => {
    const rig = new Rig();
    rig.client.start();
    rig.socket.drop(4429);
    expect(rig.status).toMatchObject({ phase: "waiting", retryInMs: 60_000 });
    rig.client.retry();
    expect(rig.sockets).toHaveLength(2);
    rig.up();
    rig.timers.advance(120_000);
    expect(rig.sockets).toHaveLength(2); // the cancelled wait does not fire as well
  });

  it("a retry asked again at once is not acted on, so a loop cannot get round the back-off", () => {
    const rig = new Rig({ maxFailures: 3, giveUpSeconds: 0 });
    rig.client.start();
    rig.socket.drop(1006);
    rig.client.retry();
    expect(rig.sockets).toHaveLength(2);
    for (let i = 0; i < 1000; i += 1) {
      rig.client.retry();
      rig.timers.advance(1);
    }
    expect(rig.sockets).toHaveLength(2);
    // The try it did start goes on as usual, to giving up.
    for (let guard = 0; guard < 10 && rig.status.phase !== "stopped"; guard += 1) {
      rig.socket.drop(1006);
      if (rig.status.phase === "waiting") rig.timers.advance(rig.status.retryInMs);
    }
    expect(rig.status).toMatchObject({ phase: "stopped", reason: "gaveUp" });
    // Later, the button works again; and once more only after the least interval.
    const before = rig.sockets.length;
    rig.client.retry();
    expect(rig.sockets).toHaveLength(before + 1);
    rig.timers.advance(RETRY_MIN_MS - 1);
    rig.client.retry();
    expect(rig.sockets).toHaveLength(before + 1);
    rig.timers.advance(1);
    rig.client.retry();
    expect(rig.sockets).toHaveLength(before + 2);
  });

  it("refuses settings that could never work, where they are given", () => {
    const base = {
      baseUrl: "http://x",
      draftId: "1",
      hello: {},
      onStatus: () => undefined,
      onMessage: () => undefined,
    };
    expect(() => new ChannelClient({ ...base, draftId: "nope" })).toThrow(RangeError);
    expect(() => new ChannelClient({ ...base, hello: { advice: true } })).toThrow(RangeError);
    expect(() => new ChannelClient({ ...base, maxFailures: 0 })).toThrow(RangeError);
    expect(() => new ChannelClient({ ...base, connectSeconds: 0 })).toThrow(RangeError);
    expect(() => new ChannelClient({ ...base, giveUpSeconds: -1 })).toThrow(RangeError);
  });
});

describe("ChannelClient on draft night", () => {
  /** A board from a server that beats every five seconds. */
  const beating: ChannelMessage = beatingLive;

  /** One try that fails as a server that is down fails: the socket never opens. */
  function downFor(rig: Rig, ms: number): number {
    let tries = 0;
    const end = rig.timers.time + ms;
    for (let guard = 0; guard < 10_000 && rig.timers.time < end; guard += 1) {
      if (rig.status.phase === "connecting") {
        rig.socket.drop(1006);
        tries += 1;
      }
      const status = rig.status;
      if (status.phase !== "waiting") break;
      rig.timers.advance(Math.min(status.retryInMs, end - rig.timers.time));
    }
    return tries;
  }

  it("rides out a server that is down for five minutes, and is back when it is", () => {
    // A deploy that is slow to come up, or a home router restarting: twelve failed
    // tries take about four minutes, which used to stop the panel until the person
    // noticed and pressed Retry.
    const rig = new Rig();
    rig.client.start();
    rig.up();
    rig.timers.advance(60_000);
    rig.socket.drop(1012); // the server restarts...
    const tries = downFor(rig, 5 * 60_000); // ...and stays down five minutes
    expect(tries).toBeGreaterThan(12);
    expect(rig.status.phase).not.toBe("stopped");
    // The server is back: the next try finds it, within one wait of 30 s (+25%).
    const backAt = rig.timers.time;
    for (let guard = 0; guard < 1000 && rig.status.phase !== "connecting"; guard += 1) {
      rig.timers.advance(100);
    }
    expect(rig.timers.time - backAt).toBeLessThanOrEqual(37_500);
    rig.up();
    expect(rig.status).toEqual({ phase: "open" });
  });

  it("gives up only once both the tries and the time have run out", () => {
    const rig = new Rig({ maxFailures: 3, giveUpSeconds: 600 });
    rig.client.start();
    downFor(rig, 599_000);
    expect(rig.status.phase).not.toBe("stopped");
    downFor(rig, 60_000);
    expect(rig.status).toMatchObject({ phase: "stopped", reason: "gaveUp" });
    expect(rig.timers.waiting).toBe(0);
  });

  it("drops a connection that goes silent, and connects again", () => {
    // A dead network says nothing: no close comes, the socket looks open.
    const rig = new Rig();
    rig.client.start();
    rig.socket.open();
    rig.socket.say(beating);
    rig.timers.advance(QUIET_MIN_MS - 1);
    expect(rig.status).toEqual({ phase: "open" });
    rig.timers.advance(1);
    expect(rig.sockets[0]?.closedWith).not.toBeNull();
    expect(rig.status).toMatchObject({ phase: "waiting", why: "the server went quiet" });
    rig.timers.advance(2_500);
    expect(rig.sockets).toHaveLength(2);
  });

  it("is kept open by beats, which are not passed on", () => {
    const rig = new Rig();
    rig.client.start();
    rig.socket.open();
    rig.socket.say(beating);
    for (let i = 0; i < 20; i += 1) {
      rig.timers.advance(5_000);
      rig.socket.say({ type: "beat" });
    }
    expect(rig.status).toEqual({ phase: "open" });
    expect(rig.sockets).toHaveLength(1);
    expect(rig.messages).toEqual([beating]);
    expect(rig.problems).toEqual([]);
  });

  describe("looked at again with a connection that still looks open", () => {
    const looked = (away: number): Rig => {
      const rig = new Rig();
      rig.client.start();
      rig.socket.open();
      rig.socket.say(beating);
      rig.timers.advance(away);
      rig.client.online();
      return rig;
    };

    it("makes a dead one again at once after a longer absence", () => {
      const rig = looked(12_000);
      expect(rig.status).toEqual({ phase: "open" }); // what arrived meanwhile is read first
      rig.timers.advance(LOOK_MIN_MS);
      expect(rig.sockets).toHaveLength(2);
      expect(rig.sockets[0]?.closedWith).not.toBeNull();
      expect(rig.status.phase).toBe("connecting"); // no back-off
    });

    it("gives a short absence one beat, not three", () => {
      const rig = looked(2_000);
      const beat = (beatingLive.beatSeconds ?? 0) * 1000;
      rig.timers.advance(beat + LOOK_LATE_MS - 2_000 - 1);
      expect(rig.sockets).toHaveLength(1);
      rig.timers.advance(1);
      expect(rig.sockets).toHaveLength(2);
      expect(beat + LOOK_LATE_MS).toBeLessThan(QUIET_MIN_MS);
    });

    it("keeps a live one, and counts its silence as before after that", () => {
      const rig = looked(12_000);
      rig.socket.say({ type: "beat" });
      rig.timers.advance(QUIET_MIN_MS - 1);
      expect(rig.sockets).toHaveLength(1);
      expect(rig.status).toEqual({ phase: "open" });
    });

    it("goes by the wall clock: a phone's own timers stand still while it sleeps", () => {
      const rig = looked(0);
      rig.socket.say({ type: "beat" });
      rig.timers.asleep = 60_000;
      rig.client.online();
      rig.timers.advance(LOOK_MIN_MS);
      expect(rig.sockets).toHaveLength(2);
    });
  });

  it("does not count the silence of an older server, which sends no beats", () => {
    const rig = new Rig();
    rig.client.start();
    rig.up(); // a board without beatSeconds
    rig.timers.advance(3_600_000);
    expect(rig.status).toEqual({ phase: "open" });
    expect(rig.sockets).toHaveLength(1);
  });

  it("stops counting the silence of a socket it has let go of", () => {
    const rig = new Rig();
    rig.client.start();
    rig.socket.open();
    rig.socket.say(beating);
    rig.client.stop();
    rig.timers.advance(QUIET_MIN_MS * 4);
    expect(rig.status).toMatchObject({ phase: "stopped", reason: "stopped" });
    expect(rig.timers.waiting).toBe(0);
  });

  it("tries at once when the browser says the network is back", () => {
    const rig = new Rig();
    rig.client.start();
    rig.up();
    rig.timers.advance(60_000);
    rig.socket.drop(1006);
    downFor(rig, 120_000); // well into the 30-second waits
    expect(rig.status).toMatchObject({ phase: "waiting" });
    const before = rig.sockets.length;
    rig.client.online();
    expect(rig.sockets).toHaveLength(before + 1);
    expect(rig.status.phase).toBe("connecting");
    rig.client.online(); // already trying: nothing more
    expect(rig.sockets).toHaveLength(before + 1);
    rig.up();
    rig.client.online(); // open: left alone
    expect(rig.sockets).toHaveLength(before + 1);
    expect(rig.timers.waiting).toBe(0); // the old wait does not fire as well
  });

  it("drops an open connection at once when the browser says the network is gone", () => {
    const rig = new Rig();
    rig.client.start();
    rig.up();
    rig.timers.advance(10_000); // far less than the silence that would show it
    rig.client.offline();
    expect(rig.sockets[0]?.closedWith).not.toBeNull();
    expect(rig.status).toMatchObject({ phase: "waiting", why: "the network went offline" });
    // ... and the network coming back reconnects at once.
    const before = rig.sockets.length;
    rig.client.online();
    expect(rig.sockets).toHaveLength(before + 1);
    expect(rig.status.phase).toBe("connecting");
    expect(rig.timers.waiting).toBe(1); // only the connect timeout
    rig.up();
    expect(rig.status).toEqual({ phase: "open" });
  });

  it("drops a connecting channel when the browser says the network is gone", () => {
    const rig = new Rig();
    rig.client.start();
    expect(rig.status.phase).toBe("connecting");
    rig.client.offline();
    expect(rig.status).toMatchObject({ phase: "waiting" });
    expect(rig.sockets).toHaveLength(1);
  });

  it("ignores 'offline' when waiting, stopped or not started, and a wrong 'offline' mends itself", () => {
    const rig = new Rig();
    rig.client.offline(); // idle
    expect(rig.status).toEqual({ phase: "idle" });
    rig.client.start();
    rig.socket.drop(1006);
    const waiting = rig.status;
    rig.client.offline();
    expect(rig.status).toBe(waiting); // already waiting: nothing changes
    rig.client.stop();
    rig.client.offline();
    expect(rig.status).toMatchObject({ phase: "stopped", reason: "stopped" });
    // The browser was wrong: the next try simply works.
    rig.client.start();
    rig.up();
    rig.client.offline();
    expect(rig.status.phase).toBe("waiting");
    rig.timers.advance(1_250);
    rig.up();
    expect(rig.status).toEqual({ phase: "open" });
  });

  it("still gives up only after 12 tries and 30 minutes", () => {
    const rig = new Rig();
    rig.client.start();
    downFor(rig, 29 * 60_000);
    expect(rig.status.phase).not.toBe("stopped");
    downFor(rig, 3 * 60_000);
    expect(rig.status).toMatchObject({ phase: "stopped", reason: "gaveUp" });
  });

  it("starts over when the network is back after it had given up", () => {
    const rig = new Rig({ maxFailures: 2, giveUpSeconds: 0 });
    rig.client.start();
    downFor(rig, 60_000);
    expect(rig.status).toMatchObject({ phase: "stopped", reason: "gaveUp" });
    rig.client.online();
    expect(rig.status).toEqual({ phase: "connecting", attempt: 1 });
    rig.client.stop();
    rig.client.online(); // stopped on purpose: stays stopped
    expect(rig.status).toMatchObject({ phase: "stopped", reason: "stopped" });
  });

  it("believes a server's beat within bounds", () => {
    expect(quietFor(undefined)).toBeNull();
    expect(quietFor(0)).toBeNull();
    expect(quietFor(-5)).toBeNull();
    expect(quietFor("5")).toBeNull();
    expect(quietFor(Number.NaN)).toBeNull();
    expect(quietFor(1)).toBe(QUIET_MIN_MS);
    expect(quietFor(10)).toBe(30_000);
    expect(quietFor(1e9)).toBe(180_000);
  });
});
