/**
 * The contract with the backend, held from both sides:
 *
 * - `channel-recorded.json` is what the backend's own live channel sent (recorded by
 *   scripts/record_channel.py). Every message in it must match the backend's schema
 *   exactly, with every property present, which is what the generated types claim,
 *   and must pass this client's own reader.
 * - the made-up draft the demo and the other tests use must match the same schema,
 *   so the tests can't drift into testing shapes the server never sends.
 */
import { readFileSync } from "node:fs";

import { describe, expect, it } from "vitest";

import { parseMessage } from "../src/core/messages";
import { reduce, EMPTY_STATE } from "../src/core/state";
import { buildView } from "../src/core/view";
import { demoDraftReport, demoMessages } from "../src/demo/scenario";
import committed from "./fixtures/channel-recorded.json";
import { channelProblems } from "./schema";

// CI records the channel afresh from the backend in the same commit and points this
// at the new file, so the check is against what the backend sends today and not only
// against what it sent when the fixture was committed.
const fresh = process.env.OTC_RECORDED_CHANNEL;
const messages = (fresh ? JSON.parse(readFileSync(fresh, "utf8")) : committed) as Record<
  string,
  unknown
>[];

describe("what the backend really sends", () => {
  it("is a board, predictions and advice for three states of a draft, an auction's block, then a draft report", () => {
    expect(messages.map((message) => message.type)).toEqual([
      "live",
      "availability",
      "advice",
      "live",
      "availability",
      "advice",
      "live",
      "availability",
      "advice",
      "block",
      "block",
      "report",
    ]);
  });

  it.each(messages.map((message, index) => [index, message.type, message] as const))(
    "message %i (%s) matches the schema the types were generated from",
    (_index, _type, message) => {
      expect(channelProblems(message)).toEqual([]);
    },
  );

  it.each(messages.map((message, index) => [index, message.type, message] as const))(
    "message %i (%s) is accepted by the client's reader",
    (_index, _type, message) => {
      const result = parseMessage(JSON.stringify(message));
      expect(result).toEqual({ ok: true, message });
    },
  );

  it("builds a panel for the recorded draft at every step without tripping", () => {
    let state = EMPTY_STATE;
    for (const message of messages) {
      const result = parseMessage(JSON.stringify(message));
      if (!result.ok || result.message.type === "beat") throw new Error("unreadable");
      state = reduce(state, { kind: "message", message: result.message });
      const view = buildView(state, 2, Date.parse("2027-08-01T00:00:00Z"));
      expect(view.hasBoard).toBe(true);
      expect(view.me?.slot).toBe(2);
    }
    const view = buildView(state, 2, 0);
    expect(view.advice.status).toBe("ready");
    expect(view.odds.status).toBe("ready");
    expect(view.advice.fresh && view.odds.fresh).toBe(true);
    expect(view.report?.status).toBe("ready");
    expect(view.report?.mine?.name).toBe("Team 2");
  });
});

describe("the made-up draft", () => {
  const at = { slot: 7, lastPickAt: "2027-08-28T18:00:00Z" };
  it.each([0, 1, 6, 26, 30, 47])("after %i picks it has the server's shapes", (picksMade) => {
    for (const message of demoMessages({ ...at, picksMade })) {
      expect(channelProblems(message as unknown as Record<string, unknown>)).toEqual([]);
      expect(parseMessage(JSON.stringify(message)).ok).toBe(true);
    }
  });

  it("has the server's shape for its draft report", () => {
    const message = demoDraftReport();
    expect(channelProblems(message as unknown as Record<string, unknown>)).toEqual([]);
  });
});
