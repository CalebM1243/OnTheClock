/**
 * The extension's channel client (`ChannelClient`, the code the background worker
 * runs) driven from Node for the backend's draft-night chaos test
 * (`backend/tests/chaos/test_draft_night_chaos.py`).
 *
 *     node client.mjs BASE_URL DRAFT_ID SLOT
 *
 * Prints one JSON line per thing that happens (a status, a message), with the time
 * in milliseconds since start. Reads commands on stdin, one per line:
 * `reload` (the tab was reloaded: a new client, as the page would make),
 * `online` (the browser says the network is back), `quit`.
 */
import { ChannelClient, type ChannelStatus } from "../../src/core/channel";
import type { ChannelMessage } from "../../src/core/messages";
import { createInterface } from "node:readline";

const [baseUrl, draftId, slotText] = process.argv.slice(2);
if (baseUrl === undefined || draftId === undefined || slotText === undefined) {
  console.error("usage: client.mjs BASE_URL DRAFT_ID SLOT");
  process.exit(2);
}
const slot = Number(slotText);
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
        // In an auction the bids to make are the advice; in a snake, the picks.
        best:
          (message.advice.auction?.options ?? message.advice.advice.options)[0]?.playerId ?? null,
        auction: message.advice.auction !== null && message.advice.auction !== undefined,
      };
    case "availability":
      return { type: "availability", version: message.report.engineVersion };
    default:
      return { type: message.type };
  }
}

function make(): ChannelClient {
  return new ChannelClient({
    baseUrl: baseUrl as string,
    draftId: draftId as string,
    hello: { slot, top: 50, advice: true, adviceTop: 10 },
    onMessage: (message) => say({ ev: "message", ...summary(message) }),
    onStatus: (status: ChannelStatus) => say({ ev: "status", ...status }),
    onProblem: (problem) => say({ ev: "problem", problem }),
  });
}

let client = make();
client.start();

createInterface({ input: process.stdin }).on("line", (line) => {
  const command = line.trim();
  if (command === "reload") {
    client.stop();
    client = make();
    client.start();
  } else if (command === "online") {
    client.online();
  } else if (command === "quit") {
    client.stop();
    process.exit(0);
  }
});
