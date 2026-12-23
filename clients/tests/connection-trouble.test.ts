/** The real channel client, state and view together: how the panel reads a connection
 * that held for a while and then dropped (the normal case on draft night). */
import { describe, expect, it } from "vitest";

import { ChannelClient, type SocketLike } from "../src/core/channel";
import { reduce } from "../src/core/state";
import { buildView } from "../src/core/view";
import { FakeTimers, demoState } from "./helpers";

class Rig {
  readonly timers = new FakeTimers();
  readonly sockets: SocketLike[] = [];
  state = demoState();
  readonly client: ChannelClient;

  constructor() {
    this.client = new ChannelClient({
      baseUrl: "http://x",
      draftId: "123456",
      hello: { token: "t", slot: 7 },
      timers: this.timers,
      random: () => 0.5,
      createSocket: () => {
        const socket: SocketLike = {
          onopen: null,
          onmessage: null,
          onclose: null,
          onerror: null,
          send: () => undefined,
          close: () => undefined,
        };
        this.sockets.push(socket);
        return socket;
      },
      onStatus: (status) => {
        this.state = reduce(this.state, { kind: "status", status, at: this.timers.time });
      },
      onMessage: () => undefined,
    });
  }

  /** The server answers on the newest socket: the channel is open. */
  hears(): void {
    const socket = this.sockets.at(-1)!;
    socket.onmessage?.({ data: JSON.stringify({ type: "beat" }) });
  }

  go(ms: number): void {
    this.timers.advance(ms);
  }

  /** What the panel says now. */
  view() {
    const view = buildView(this.state, 7, this.timers.time);
    return {
      phase: this.state.connection.phase,
      title: view.advice.title,
      notice: view.connection.detail,
      lost: view.advice.connectionLost,
      canRetry: view.connection.canRetry,
    };
  }
}

describe("a connection that held for a minute and then dropped", () => {
  it("keeps saying so through the first retry, a failed retry, and 'Try now'", () => {
    const rig = new Rig();
    rig.client.start();
    rig.go(100);
    rig.hears();
    rig.go(60_000); // held for over 30 s: the channel counts the next try from zero
    expect(rig.view()).toMatchObject({ phase: "open", title: "Best pick now", lost: false });
    rig.client.offline();
    const lost = rig.view();
    expect(lost).toMatchObject({ phase: "waiting", lost: true });
    expect(lost.title).toBe("Best pick as of a moment ago");
    // The first retry is running ("connecting", attempt 1): still the same trouble.
    rig.go(2_100);
    const trying = rig.view();
    expect(trying).toMatchObject({ phase: "connecting", lost: true, canRetry: true });
    expect(trying.title).toBe("Best pick as of 2 s ago");
    expect(trying.notice).toContain("Trying again now");
    rig.go(9_000);
    expect(rig.view().title).toBe("Best pick as of 11 s ago");
    // It fails: waiting again, and the age did not start over.
    rig.sockets.at(-1)!.onclose?.({ code: 1006, reason: "" });
    const failed = rig.view();
    expect(failed).toMatchObject({ phase: "waiting", lost: true });
    expect(failed.title).toBe("Best pick as of 11 s ago");
    // "Try now" (retry, which counts from zero again): still the same trouble.
    rig.go(4_000);
    rig.client.retry();
    const pressed = rig.view();
    expect(pressed).toMatchObject({ phase: "connecting", lost: true });
    expect(pressed.title).toBe("Best pick as of 15 s ago");
    expect(pressed.notice).toContain("Connection lost 15 s ago");
    // The server answers: all well, and the title is the plain one again.
    rig.hears();
    expect(rig.view()).toMatchObject({ phase: "open", title: "Best pick now", lost: false });
  });

  it("is not trouble when the channel ends because the draft is over or it was stopped", () => {
    const rig = new Rig();
    rig.client.start();
    rig.hears();
    rig.client.stop();
    expect(rig.view()).toMatchObject({ phase: "stopped", lost: false });
    rig.client.start();
    expect(rig.view()).toMatchObject({ phase: "connecting", lost: false, canRetry: false });
  });
});
