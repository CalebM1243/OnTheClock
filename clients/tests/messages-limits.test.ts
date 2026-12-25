/**
 * The limits and ranges in message reading (found by breaking them on purpose): a
 * value one past a limit is refused, a value on it is read, so a server bug cannot
 * put numbers the panel can't show onto the board.
 */
import { describe, expect, it } from "vitest";

import { MAX_MESSAGE_CHARS, MAX_NEWS_FLAGS, parseMessage } from "../src/core/messages";
import { demoMessages, demoNews } from "../src/demo/scenario";
import { demo } from "./helpers";

const [live, availability, advice] = demoMessages(demo({ picksMade: 30 }));
const news = demoNews(advice);
const ok = (value: unknown) => parseMessage(JSON.stringify(value)).ok;
const edit = <T>(message: T, change: (copy: any) => void): T => {
  const copy = structuredClone(message);
  change(copy);
  return copy;
};

describe("size", () => {
  it("reads a message of exactly the most, refuses one character more", () => {
    const base = JSON.stringify({ type: "unavailable", detail: "" });
    const pad = (n: number) => JSON.stringify({ type: "unavailable", detail: "x".repeat(n) });
    const room = MAX_MESSAGE_CHARS - base.length;
    expect(parseMessage(pad(room)).ok).toBe(true);
    expect(parseMessage(pad(room + 1))).toEqual({ ok: false, problem: "message too large" });
  });

  it("says how many problems there are past the first three", () => {
    const bad = edit(live, (m) => {
      m.snapshot.status = 1;
      m.snapshot.stale = 1;
      m.snapshot.picksMade = "x";
      m.snapshot.picksLeft = "x";
    });
    const three = parseMessage(JSON.stringify(bad));
    expect(three.ok).toBe(false);
    expect("problem" in three ? three.problem : "").toMatch(/\(\+\d+ more\)$/);
    const exactly = edit(live, (m) => {
      m.snapshot.status = 1;
      m.snapshot.stale = 1;
      m.snapshot.picksMade = "x";
    });
    const r = parseMessage(JSON.stringify(exactly));
    expect("problem" in r ? r.problem : "").toBe(
      "bad live message: snapshot.status; snapshot.stale; snapshot.picksMade",
    );
  });
});

describe("chances and counts", () => {
  it("a chance runs from 0 to 1 and no further", () => {
    const withChance = (p: unknown) => edit(advice, (m) => (m.advice.advice.options[0].pHere = p));
    expect(ok(withChance(0))).toBe(true);
    expect(ok(withChance(1))).toBe(true);
    expect(ok(withChance(1.0001))).toBe(false);
    expect(ok(withChance(-0.0001))).toBe(false);
    expect(ok(withChance(Number.NaN))).toBe(false);
  });

  it("a count is a whole number from 0, and the team count at least 1", () => {
    const count = (path: (m: any) => void) => ok(edit(live, path));
    expect(count((m) => (m.snapshot.picksMade = 0))).toBe(true);
    expect(count((m) => (m.snapshot.picksMade = -1))).toBe(false);
    expect(count((m) => (m.snapshot.picksMade = 1.5))).toBe(false);
    expect(count((m) => (m.snapshot.context.settings.teams = 1))).toBe(true);
    expect(count((m) => (m.snapshot.context.settings.teams = 0))).toBe(false);
  });

  it("a points figure may be negative or fractional but never infinite", () => {
    const points = (v: unknown) => ok(edit(advice, (m) => (m.advice.advice.options[0].points = v)));
    expect(points(-3.5)).toBe(true);
    expect(points(null)).toBe(false);
    expect(points("1")).toBe(false);
    expect(JSON.stringify({ x: Number.POSITIVE_INFINITY })).toBe('{"x":null}'); // no infinity on the wire
  });
});

describe("news flags", () => {
  const flag = news.flags[0]!;
  const withFlags = (flags: unknown[]) => ({ ...news, flags });

  it("takes up to the most flags and refuses one more", () => {
    expect(ok(withFlags(Array.from({ length: MAX_NEWS_FLAGS }, () => flag)))).toBe(true);
    expect(ok(withFlags(Array.from({ length: MAX_NEWS_FLAGS + 1 }, () => flag)))).toBe(false);
    expect(MAX_NEWS_FLAGS).toBe(100);
    expect(ok(withFlags([]))).toBe(true);
  });

  it("limits a summary to 600 characters and links to 3", () => {
    const f = (change: Record<string, unknown>) => ok(withFlags([{ ...flag, ...change }]));
    expect(f({ summary: "x".repeat(600) })).toBe(true);
    expect(f({ summary: "x".repeat(601) })).toBe(false);
    expect(f({ links: ["a", "b", "c"] })).toBe(true);
    expect(f({ links: ["a", "b", "c", "d"] })).toBe(false);
    expect(f({ links: [] })).toBe(true);
    expect(f({ links: ["a", 3] })).toBe(false);
  });

  it("knows its six kinds and two severities", () => {
    const f = (change: Record<string, unknown>) => ok(withFlags([{ ...flag, ...change }]));
    for (const kind of ["injury", "depth_chart", "holdout", "suspension", "trade", "other"])
      expect(f({ kind })).toBe(true);
    expect(f({ kind: "rumor" })).toBe(false);
    expect(f({ kind: 3 })).toBe(false);
    expect(f({ severity: "minor" })).toBe(true);
    expect(f({ severity: "major" })).toBe(true);
    expect(f({ severity: "huge" })).toBe(false);
  });

  it("a time is text of at most 40 characters that is a date", () => {
    const f = (checkedAt: unknown) => ok(withFlags([{ ...flag, checkedAt }]));
    expect(f("2027-08-28T17:58:10Z")).toBe(true);
    expect(f("not a date")).toBe(false);
    expect(f(20270828)).toBe(false);
    const stamp = (length: number) => `2027-08-28T17:58:10.${"0".repeat(length - 21)}Z`;
    expect(stamp(40)).toHaveLength(40);
    expect(f(stamp(40))).toBe(true);
    expect(f(stamp(41))).toBe(false);
  });
});

describe("a followed feed that moved", () => {
  const moved = (slot: unknown, draftId = `espn-${"0a".repeat(16)}`) =>
    ok({ type: "moved", draftId, slot });

  it("needs a feed id, and a column from 1 to 64 or none", () => {
    expect(moved(null)).toBe(true);
    expect(moved(1)).toBe(true);
    expect(moved(64)).toBe(true);
    expect(moved(0)).toBe(false);
    expect(moved(65)).toBe(false);
    expect(moved(2.5)).toBe(false);
    expect(moved(3, "123")).toBe(false);
    expect(moved(3, `espn-${"0a".repeat(15)}`)).toBe(false);
    expect(ok({ type: "moved", slot: 3 })).toBe(false);
  });
});

describe("what the report may say about history", () => {
  it("reads a report with no history or a good one, and leaves a bad one out of it", () => {
    const h = (history: unknown) => {
      const r = parseMessage(
        JSON.stringify(edit(availability, (m) => (m.report.history = history))),
      );
      return r.ok ? (r.message as any).report.history : "refused";
    };
    const good = {
      draftsUsed: 0,
      managers: [],
      managersMatched: 0,
      managersTotal: 0,
      notes: ["a"],
      otherLeagueDrafts: 0,
      seasons: [],
    };
    expect(h(null)).toBeNull();
    expect(h(undefined)).toBeUndefined();
    expect(h(good)).toEqual(good);
    for (const bad of [{ notes: [3] }, { notes: "a" }, {}, "x", 5]) expect(h(bad)).toBeNull();
  });
});
