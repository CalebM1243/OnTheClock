/** A slow draft's clock stands still overnight, and a draft without a limit has none
 * (#1580). Times are written in UTC, the zone Sleeper's pause is given in. */

import { describe, expect, it } from "vitest";

import { type NightPause, pausedMs, pausedUntil } from "../src/core/night-pause";
import { EMPTY_STATE, reduce } from "../src/core/state";
import { buildView, estimateSecondsLeft } from "../src/core/view";
import { demoMessages, demoSnapshot } from "../src/demo/scenario";
import { demo } from "./helpers";
import type { DraftSnapshot } from "../src/core/api.gen";

const HOUR = 3600;
const at = (day: number, hour: number, minute = 0) => Date.UTC(2026, 7, day, hour, minute);
/** 11 PM to 8 AM. */
const NIGHT: NightPause = { startMinute: 23 * 60, endMinute: 8 * 60 };

function board(lastPickAt: number, hoursAPick: number, pause?: NightPause) {
  return {
    status: "drafting",
    picks: [{ pickNo: 1, isKeeper: false, pickedAt: new Date(lastPickAt).toISOString() }],
    onTheClock: { pickNo: 2 },
    context: { startTime: null, settings: { pickTimerSeconds: hoursAPick * HOUR, teams: 10 } },
    ...(pause === undefined ? {} : { pause }),
  } as unknown as DraftSnapshot & { pause?: NightPause };
}

describe("the time left in a draft that pauses at night", () => {
  it("stands still while the night lasts", () => {
    // Last pick 9:30 PM: 90 minutes ran before 11 PM, and no more until 8 AM.
    const snapshot = board(at(1, 21, 30), 9, NIGHT);
    expect(estimateSecondsLeft(snapshot, at(2, 6, 30))).toBe(7.5 * HOUR);
    expect(estimateSecondsLeft(snapshot, at(2, 7, 59))).toBe(7.5 * HOUR);
    expect(estimateSecondsLeft(snapshot, at(2, 9))).toBe(6.5 * HOUR);
  });

  it("starts a pick made in the night when the night ends", () => {
    const snapshot = board(at(2, 6, 30), 8, NIGHT);
    expect(estimateSecondsLeft(snapshot, at(2, 7))).toBe(8 * HOUR);
    expect(estimateSecondsLeft(snapshot, at(2, 9))).toBe(7 * HOUR);
  });

  it("counts both nights of a long pick", () => {
    // 22:00 on day 1 to 09:00 on day 3 is 35 hours, 18 of them paused.
    expect(estimateSecondsLeft(board(at(1, 22), 24, NIGHT), at(3, 9))).toBe(7 * HOUR);
  });

  it("is right in the minute the pause starts and the minute it ends", () => {
    const snapshot = board(at(1, 22, 59), 9, NIGHT);
    expect(estimateSecondsLeft(snapshot, at(1, 23))).toBe(9 * HOUR - 60);
    expect(estimateSecondsLeft(snapshot, at(2, 8))).toBe(9 * HOUR - 60);
    expect(estimateSecondsLeft(snapshot, at(2, 8, 1))).toBe(9 * HOUR - 120);
  });

  it("works for a pause inside one day", () => {
    const morning = { startMinute: 3 * 60, endMinute: 15 * 60 };
    expect(estimateSecondsLeft(board(at(1, 2), 8, morning), at(1, 16))).toBe(6 * HOUR);
    expect(pausedUntil(at(1, 3), morning)).toBe(at(1, 15));
    expect(pausedUntil(at(1, 15), morning)).toBeNull();
    expect(pausedMs(at(1, 4), at(1, 5), morning)).toBe(HOUR * 1000);
  });

  it("is what it was without a pause, and says nothing for a pick months old", () => {
    expect(estimateSecondsLeft(board(at(1, 21, 30), 9), at(2, 7))).toBeNull();
    expect(estimateSecondsLeft(board(at(1, 21, 30), 9), at(1, 22))).toBe(8.5 * HOUR);
    expect(estimateSecondsLeft(board(at(1, 1), 9, NIGHT), at(1, 1) + 90 * 86_400_000)).toBeNull();
  });
});

describe("the pause on the channel", () => {
  const live = (extra: object) => ({
    type: "live" as const,
    feed: "following" as const,
    snapshot: { ...board(at(1, 1), 8), version: 1, picksMade: 1, context: { draftId: "1" } },
    ...extra,
  });

  it("is put on the board the clock is worked from", () => {
    const state = reduce(EMPTY_STATE, {
      kind: "message",
      message: live({ pauseStartMinute: 1380, pauseEndMinute: 480 }) as never,
    });
    expect((state.live?.snapshot as { pause?: NightPause }).pause).toEqual(NIGHT);
  });

  it("is left off a server that says nothing, or says null", () => {
    for (const extra of [{}, { pauseStartMinute: null, pauseEndMinute: null }]) {
      const state = reduce(EMPTY_STATE, { kind: "message", message: live(extra) as never });
      expect(state.live?.snapshot).not.toHaveProperty("pause");
    }
  });
});

describe("the clock's second line", () => {
  const sub = (nowMs: number) => {
    const snapshot = demoSnapshot(demo({ picksMade: 30 }));
    const messages = demoMessages(demo({ picksMade: 30 }));
    const heard = messages.find((m) => m.type === "live")!;
    const night = { pauseStartMinute: 1380, pauseEndMinute: 480 };
    const state = reduce(EMPTY_STATE, {
      kind: "message",
      message: { ...heard, snapshot, ...night } as never,
      heardAt: nowMs,
    });
    return buildView(state, 7, nowMs).clock!.sub;
  };

  it("says when the night ends, in the person's own time", () => {
    const until = new Date(at(2, 8)).toLocaleTimeString("en-US", {
      hour: "numeric",
      minute: "2-digit",
    });
    expect(sub(at(2, 6))).toMatch(new RegExp(`^Paused until ${until} · `));
    expect(sub(at(2, 9))).not.toContain("Paused");
  });
});
