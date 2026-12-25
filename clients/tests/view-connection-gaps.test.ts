/**
 * Gaps in the words about a lost connection (found by breaking the code on purpose).
 * On the clock the person reads these to decide whether the board is stale, so the
 * seconds, the "now" and whether a board is still showing must all be exact.
 */
import { describe, expect, it } from "vitest";

import type { ChannelStatus } from "../src/core/channel";
import {
  agoWords,
  connectionView,
  secondsSince,
  spanWords,
  waitingReason,
  type ConnectionTiming,
} from "../src/core/view";

const waiting = (retryInMs: number, code = 1006): ChannelStatus => ({
  phase: "waiting",
  attempt: 2,
  retryInMs,
  why: "",
  code,
});

describe("the spans of time said aloud", () => {
  it("counts whole seconds to 59 and then whole minutes", () => {
    expect(spanWords(0)).toBe("0 s");
    expect(spanWords(0.9)).toBe("0 s");
    expect(spanWords(59.9)).toBe("59 s");
    expect(spanWords(60)).toBe("1 min");
    expect(spanWords(119.9)).toBe("1 min");
    expect(spanWords(120)).toBe("2 min");
    expect(spanWords(-5)).toBe("0 s");
  });

  it("says a moment ago under a second, then the span", () => {
    expect(agoWords(0)).toBe("a moment ago");
    expect(agoWords(0.99)).toBe("a moment ago");
    expect(agoWords(1)).toBe("1 s ago");
    expect(agoWords(61)).toBe("1 min ago");
  });

  it("counts from when it was lost, never below 0, and is null when unknown", () => {
    expect(secondsSince(null, 5_000)).toBeNull();
    expect(secondsSince(1_000, 5_999)).toBe(4);
    expect(secondsSince(1_000, 6_000)).toBe(5);
    expect(secondsSince(9_000, 5_000)).toBe(0);
  });
});

describe("a reconnecting connection, with a board still showing", () => {
  const at = (
    statusAt: number | null,
    now: number,
    troubleSince: number | null = 0,
  ): ConnectionTiming => ({
    now,
    statusAt,
    troubleSince,
  });

  it("counts the wait down from when the status came, rounding up, and says now at 0", () => {
    const status = waiting(10_000);
    const a = connectionView(status, true, at(1_000, 1_000, 1_000));
    expect(a.detail).toBe(
      "Connection lost a moment ago. Trying again in 10 s. Check the draft room before you pick.",
    );
    expect(connectionView(status, true, at(1_000, 1_001)).counting).toContain(
      "Trying again in 10 s.",
    );
    expect(connectionView(status, true, at(1_000, 10_999)).counting).toContain(
      "Trying again in 1 s.",
    );
    const now = connectionView(status, true, at(1_000, 11_000));
    expect(now.counting).toContain("Trying again now.");
    expect(now.detail).toContain("Trying again now.");
    expect(connectionView(status, true, at(1_000, 20_000)).counting).toContain("Trying again now.");
  });

  it("splits the words into a steady alert and the counting part", () => {
    const view = connectionView(waiting(5_000), true, at(0, 3_000, 0));
    expect(view).toMatchObject({
      tone: "problem",
      label: "Reconnecting",
      canRetry: true,
      needsSettings: false,
      retryLabel: "Try now",
      alert: "Connection lost. Check the draft room before you pick.",
      counting: "Lost 3 s ago. Trying again in 2 s.",
      lostFor: 3,
    });
  });

  it("leaves out how long ago when the trouble's start is not known", () => {
    const view = connectionView(waiting(5_000), true, at(0, 3_000, null));
    expect(view.counting).toBe("Trying again in 2 s.");
    expect(view.detail).toBe(
      "Lost the connection. Trying again in 2 s. Check the draft room before you pick.",
    );
    expect(view).not.toHaveProperty("lostFor");
  });

  it("without a clock, says the whole wait (at least 1 s) and that the board may be behind", () => {
    expect(connectionView(waiting(10_000), true).detail).toBe(
      "Lost the connection. Trying again in 10 s; the board below may be behind.",
    );
    expect(connectionView(waiting(100), true).detail).toContain("in 1 s;");
    expect(connectionView(waiting(10_000), true, at(null, 5_000)).detail).toContain("in 10 s;");
    expect(connectionView(waiting(10_000), true).alert).toBeUndefined();
  });

  it("with no board says why, and no alert or counting parts", () => {
    const view = connectionView(waiting(4_000, 4503), false, at(0, 1_000));
    expect(view.detail).toBe(
      "The server can't read this draft from Sleeper right now. Trying again in 3 s.",
    );
    expect(view.alert).toBeUndefined();
    expect(view.counting).toBeUndefined();
    expect(connectionView(waiting(4_000, 4503), false, at(0, 4_000)).detail).toMatch(
      /Trying again now\.$/,
    );
  });
});

describe("a try after a drop", () => {
  const timing = (troubleSince: number | null): ConnectionTiming => ({
    now: 8_000,
    statusAt: 8_000,
    troubleSince,
  });

  it("with a board showing says it was lost and that it is trying now", () => {
    const view = connectionView({ phase: "connecting", attempt: 1 }, true, timing(2_000));
    expect(view).toMatchObject({
      label: "Reconnecting",
      tone: "busy",
      canRetry: true,
      retryLabel: "Try now",
      counting: "Lost 6 s ago. Trying again now.",
      detail: "Connection lost 6 s ago. Trying again now. Check the draft room before you pick.",
    });
  });

  it("is plain Connecting the first time, whatever the clock says", () => {
    const first = connectionView({ phase: "connecting", attempt: 1 }, false, timing(null));
    expect(first).toMatchObject({
      label: "Connecting",
      canRetry: false,
      detail: null,
      tone: "busy",
    });
    expect(connectionView({ phase: "connecting", attempt: 1 }, true).label).toBe("Connecting");
  });

  it("is Reconnecting without a board, with no Try now, and for a numbered second attempt", () => {
    const noBoard = connectionView({ phase: "connecting", attempt: 3 }, false, timing(2_000));
    expect(noBoard).toMatchObject({ label: "Reconnecting", canRetry: false, detail: null });
    expect(noBoard.retryLabel).toBeUndefined();
    expect(connectionView({ phase: "connecting", attempt: 2 }, true).label).toBe("Reconnecting");
    expect(connectionView({ phase: "connecting", attempt: 2 }, true).detail).toBeNull();
  });
});

describe("why a try failed", () => {
  it.each([
    [4429, "The server is limiting how often you connect (too many requests, 429)."],
    [4503, "The server can't read this draft from Sleeper right now."],
    [4408, "The server did not get the first message in time."],
    [1001, "The server is restarting."],
    [1012, "The server is restarting."],
    [4000, "The server is restarting."],
    [1006, "Can't reach the server (no network, a blocked address, or the server is down)."],
    [undefined, "Can't reach the server (no network, a blocked address, or the server is down)."],
    [4430, "The server closed the connection (code 4430)."],
    [1002, "The server closed the connection (code 1002)."],
  ])("code %s", (code, words) => {
    expect(waitingReason(code)).toBe(words);
  });
});
