import { describe, expect, it } from "vitest";

import { forgetOnDevice } from "../src/site/sign-out";
import {
  keepAnswer,
  LAST_ANSWER_KEY,
  lastAnswer,
  LARGEST_ENTRY,
  type AnswerId,
} from "../src/league/last-answer";

const HOUR = 3_600_000;
const ID: AnswerId = { what: "lineup", platform: "sleeper", league: "1", username: "me", who: "a" };
const isText = (body: unknown): body is string => typeof body === "string";

function store(start = new Map<string, string>()) {
  return {
    getItem: (key: string) => start.get(key) ?? null,
    setItem: (key: string, value: string) => void start.set(key, value),
    removeItem: (key: string) => void start.delete(key),
  };
}

const read = (s: ReturnType<typeof store>, id = ID, now = HOUR) =>
  lastAnswer(s, id, 24 * HOUR, now, isText);

describe("the last answer", () => {
  it("comes back with the time it was saved, for up to the age asked", () => {
    const s = store();
    keepAnswer(s, ID, "answer", 0);
    expect(read(s)).toEqual({ body: "answer", savedAt: 0 });
    expect(read(s, ID, 25 * HOUR)).toBeNull();
  });

  it.each([
    { username: "other" },
    { league: "2" },
    { platform: "espn" },
    { who: "b" },
    { what: "waivers" },
  ])("is never shown for %j", (change) => {
    const s = store();
    keepAnswer(s, ID, "answer", 0);
    expect(read(s, { ...ID, ...change })).toBeNull();
  });

  it("keeps three of a kind, newest first, and each kind apart", () => {
    const s = store();
    for (const n of [1, 2, 3, 4]) keepAnswer(s, { ...ID, league: `${n}` }, "answer", n);
    keepAnswer(s, { ...ID, what: "waivers" }, "moves", 0);
    expect([1, 2, 3, 4].map((n) => read(s, { ...ID, league: `${n}` }) !== null)).toEqual([
      false,
      true,
      true,
      true,
    ]);
    expect(read(s, { ...ID, what: "waivers" })?.body).toBe("moves");
  });

  it("drops one too long, along with the older one it replaces", () => {
    const s = store();
    keepAnswer(s, ID, "answer", 0);
    keepAnswer(s, ID, "x".repeat(LARGEST_ENTRY), 1);
    expect(read(s)).toBeNull();
  });

  it("treats damaged or refused storage, and a wrong shape, as nothing kept", () => {
    expect(read(store(new Map([[LAST_ANSWER_KEY, "{oops"]])))).toBeNull();
    expect(read(store(new Map([[LAST_ANSWER_KEY, "[null,5]"]])))).toBeNull();
    const refused = {
      getItem: () => {
        throw new Error("blocked");
      },
      setItem: () => {
        throw new Error("full");
      },
      removeItem: () => undefined,
    };
    expect(() => keepAnswer(refused, ID, "answer", 0)).not.toThrow();
    expect(read(refused)).toBeNull();
    const s = store();
    keepAnswer(s, ID, { old: true }, 0);
    expect(read(s)).toBeNull();
  });

  it("is gone after signing out", () => {
    const map = new Map<string, string>();
    keepAnswer(store(map), ID, "answer", 0);
    forgetOnDevice(store(map));
    expect(map.has(LAST_ANSWER_KEY)).toBe(false);
  });
});
