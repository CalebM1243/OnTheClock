/**
 * The extension's ESPN path driven from Node for the backend's ESPN chaos test
 * (`backend/tests/chaos/test_espn_draft_night_chaos.py`): the background worker's
 * `EspnRelay` (the code that starts a feed and sends the room's lines to it) and,
 * as the panel does, a `ChannelClient` on whichever feed the relay last started.
 *
 *     node espn-client.mjs BASE_URL START_FILE
 *
 * START_FILE holds the page's `espnStart` message (the league and ESPN's players).
 * Prints one JSON line per thing that happens, with the time in milliseconds since
 * start. Reads commands on stdin, one per line: `lines <JSON array>` (the room said
 * these), `reload` (the tab was reloaded: a new page, which starts again; the room's
 * INIT follows as lines), `quit`.
 */
import { readFileSync } from "node:fs";
import { createInterface } from "node:readline";

import { ChannelClient, type ChannelStatus } from "../../src/core/channel";
import type { ChannelMessage } from "../../src/core/messages";
import {
  EspnRelay,
  type CapturePort,
  type Reply,
  type WorkerToCapture,
} from "../../src/extension/espn-relay";

const [baseUrl, startFile] = process.argv.slice(2);
if (baseUrl === undefined || startFile === undefined) {
  console.error("usage: espn-client.mjs BASE_URL START_FILE");
  process.exit(2);
}
const server: string = baseUrl;
const start: unknown = JSON.parse(readFileSync(startFile, "utf-8"));
const started = performance.now();

function say(line: Record<string, unknown>): void {
  process.stdout.write(
    `${JSON.stringify({ t: Math.round(performance.now() - started), ...line })}\n`,
  );
}

function summary(message: ChannelMessage): Record<string, unknown> {
  switch (message.type) {
    case "live":
      return {
        type: "live",
        version: message.snapshot.version,
        picks: message.snapshot.picksMade,
        players: message.snapshot.picks.map((p) => p.player.platformId),
        feed: message.feed,
      };
    case "advice":
      return {
        type: "advice",
        version: message.advice.engineVersion,
        best: message.advice.advice.options[0]?.playerId ?? null,
      };
    default:
      return { type: message.type };
  }
}

const relay = new EspnRelay({
  loadSettings: () => Promise.resolve({ serverUrl: server, token: "" }),
  fetch: (url, init): Promise<Reply> => fetch(url, init),
  timers: {
    set: (callback, ms) => setTimeout(callback, ms),
    clear: (handle) => clearTimeout(handle as ReturnType<typeof setTimeout>),
    now: () => performance.now(),
  },
  log: (text) => say({ ev: "log", text }),
});

/** The panel: a channel on the page's current feed, made again when it changes (as
 * the overlay does within a second of the page hearing of a new feed). */
let channel: { feedId: string; client: ChannelClient } | null = null;

function follow(feedId: string, slot: number | null): void {
  if (channel?.feedId === feedId) return;
  channel?.client.stop();
  const client = new ChannelClient({
    baseUrl: server,
    draftId: feedId,
    // The test's team is in the league, so the server always finds its slot.
    hello: { slot: slot ?? 1, top: 50, advice: true, adviceTop: 10 },
    onMessage: (message) => say({ ev: "message", ...summary(message) }),
    onStatus: (status: ChannelStatus) => say({ ev: "status", feedId, ...status }),
    onProblem: (problem) => say({ ev: "problem", problem }),
  });
  channel = { feedId, client };
  client.start();
}

function page(): CapturePort {
  const port: CapturePort = {
    postMessage: (message: WorkerToCapture) => {
      if (port !== current) return;
      say({ ev: "capture", ...message });
      if (message.kind === "espnFeed") follow(message.feedId, message.slot);
    },
    disconnect: () => say({ ev: "capture", kind: "disconnected" }),
  };
  return port;
}

let current = page();
relay.connected(current);
relay.received(current, start);

createInterface({ input: process.stdin }).on("line", (line) => {
  const [command, ...rest] = line.trim().split(" ");
  if (command === "lines") {
    relay.received(current, { kind: "espnLines", lines: JSON.parse(rest.join(" ")) as unknown });
  } else if (command === "reload") {
    relay.disconnected(current);
    channel?.client.stop();
    channel = null;
    current = page();
    relay.connected(current);
    relay.received(current, start);
  } else if (command === "quit") {
    channel?.client.stop();
    relay.disconnected(current);
    process.exit(0);
  }
});
