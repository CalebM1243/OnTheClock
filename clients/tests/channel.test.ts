import { describe, expect, it } from "vitest";

import {
  ChannelClient,
  HINT_MIN_MS,
  PICK_SEEN,
  RETRY_MIN_MS,
  channelUrl,
  planFor,
  type ChannelStatus,
} from "../src/core/channel";
import type { ChannelMessage } from "../src/core/messages";
import { demoMessages } from "../src/demo/scenario";
import { FakeSocket, FakeTimers, demo } from "./helpers";

const [live, availability] = demoMessages(demo());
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

  constructor(extra: { maxFailures?: number; random?: () => number } = {}) {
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

  it.each([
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

  it("waits longer after each failed try, up to half a minute", () => {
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
    expect(waits).toEqual([1000, 2000, 4000, 8000, 16000, 30000, 30000, 30000]);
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
    const rig = new Rig({ maxFailures: 3 });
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
    const rig = new Rig({ maxFailures: 4 });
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
    expect(rig.status).toEqual({ phase: "waiting", attempt: 1, retryInMs: wait, why: "why" });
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
    const rig = new Rig({ maxFailures: 3 });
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
  });
});
