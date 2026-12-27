/** The star in the panel beside a draft room: the page asks the worker to save the tag. */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { TAGS_TIMEOUT_MS, type TagsFetch } from "../src/core/tags";
import { readToWorker } from "../src/extension/protocol";
import { DraftRelay } from "../src/extension/relay";
import { Saves } from "../src/extension/saves";
import type { ServerSettings } from "../src/extension/settings";

beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
});

const TAG = { playerId: "sleeper:4034", tag: "target", note: "my guy" } as const;
const save = (over: object = {}, tag: object = {}) => ({
  kind: "saveTag",
  ask: 3,
  ...over,
  tag: { ...TAG, ...tag },
});

describe("a save from the page is checked before the worker acts on it", () => {
  it("passes a tag as the server takes it", () => {
    expect(readToWorker(save())).toEqual({ kind: "saveTag", ask: 3, tag: TAG });
    expect(readToWorker(save({}, { tag: null, note: "" }))).toEqual({
      kind: "saveTag",
      ask: 3,
      tag: { playerId: "sleeper:4034", tag: null, note: "" },
    });
  });

  it("keeps only the three fields", () => {
    const read = readToWorker(save({ extra: 1 }, { updatedAt: "x", url: "https://evil.test" }));
    expect(read).toEqual({ kind: "saveTag", ask: 3, tag: TAG });
  });

  it.each([
    ["an id of another site", { playerId: "espn:4034" }],
    ["a bare id", { playerId: "4034" }],
    ["an id with a path in it", { playerId: "sleeper:../admin" }],
    ["an id too long", { playerId: `sleeper:${"a".repeat(41)}` }],
    ["an id that is no text", { playerId: 4034 }],
    ["a tag the board doesn't have", { tag: "love" }],
    ["a tag left out", { tag: undefined }],
    ["a note that is no text", { note: 5 }],
    ["a note too long", { note: "a".repeat(501) }],
  ])("refuses %s", (_what, tag) => {
    expect(readToWorker(save({}, tag))).toBeNull();
  });

  it("refuses a save without a number, or without a tag", () => {
    expect(readToWorker(save({ ask: "3" }))).toBeNull();
    expect(readToWorker(save({ ask: 1.5 }))).toBeNull();
    expect(readToWorker({ kind: "saveTag", ask: 3 })).toBeNull();
    expect(readToWorker({ kind: "saveTag", ask: 3, tag: null })).toBeNull();
    expect(readToWorker({ kind: "saveTag", ask: 3, tag: "sleeper:4034" })).toBeNull();
  });

  it("takes a note of exactly the longest length", () => {
    expect(readToWorker(save({}, { note: "a".repeat(500) }))).not.toBeNull();
  });
});

const SETTINGS: ServerSettings = { serverUrl: "https://example.test", token: "tok" };

function rig(
  status = 200,
  settings: () => Promise<ServerSettings> = () => Promise.resolve(SETTINGS),
) {
  const calls: { url: string; method?: string; body?: string; key?: string }[] = [];
  let fail: unknown;
  const fetchTags: TagsFetch = (url, init) => {
    calls.push({
      url,
      ...(init.method ? { method: init.method } : {}),
      ...(init.body ? { body: init.body } : {}),
      ...(init.headers.Authorization ? { key: init.headers.Authorization } : {}),
    });
    // eslint-disable-next-line @typescript-eslint/prefer-promise-reject-errors
    if (fail !== undefined) return Promise.reject(fail);
    return Promise.resolve({ status, json: () => Promise.resolve([]) });
  };
  const relay = new DraftRelay({
    loadSettings: settings,
    openSettings: () => undefined,
    createClient: () => ({ start() {}, stop() {}, retry() {}, offline() {}, online() {} }) as never,
    fetchTags,
  });
  const posted: unknown[] = [];
  const page = { postMessage: (m: unknown) => posted.push(m), disconnect() {} };
  relay.connected(page);
  const saved = () => posted.filter((m) => (m as { kind: string }).kind === "tagSaved");
  const puts = () => calls.filter((call) => call.method === "PUT");
  return {
    relay,
    page,
    saved,
    puts,
    failWith: (error: unknown) => {
      fail = error;
    },
  };
}

describe("the worker saves the tag with the person's key", () => {
  it("writes it to the server and says it is saved", async () => {
    const r = rig();
    r.relay.received(r.page, save());
    await vi.advanceTimersByTimeAsync(0);
    expect(r.puts()).toEqual([
      {
        url: "https://example.test/api/v1/board/notes/sleeper%3A4034",
        method: "PUT",
        body: JSON.stringify({ tag: "target", note: "my guy" }),
        key: "Bearer tok",
      },
    ]);
    expect(r.saved()).toEqual([{ kind: "tagSaved", ask: 3, ok: true }]);
  });

  it("needs no draft to be watched: the star is about the person, not the draft", async () => {
    const r = rig();
    r.relay.received(r.page, save({ ask: 9 }));
    await vi.advanceTimersByTimeAsync(0);
    expect(r.saved()).toEqual([{ kind: "tagSaved", ask: 9, ok: true }]);
  });

  it.each([409, 401, 500, 204])(
    "says it is not saved when the server answers %i",
    async (status) => {
      const r = rig(status);
      r.relay.received(r.page, save());
      await vi.advanceTimersByTimeAsync(0);
      expect(r.saved()).toEqual([{ kind: "tagSaved", ask: 3, ok: false }]);
    },
  );

  it("says it is not saved when the server can't be reached", async () => {
    const r = rig();
    r.failWith(new TypeError("Failed to fetch"));
    r.relay.received(r.page, save());
    await vi.advanceTimersByTimeAsync(0);
    expect(r.saved()).toEqual([{ kind: "tagSaved", ask: 3, ok: false }]);
  });

  it("says it is not saved, and writes nothing, without settings or with a bad address", async () => {
    const lost = rig(200, () => Promise.reject(new Error("storage gone")));
    lost.relay.received(lost.page, save());
    await vi.advanceTimersByTimeAsync(0);
    expect(lost.saved()).toEqual([{ kind: "tagSaved", ask: 3, ok: false }]);
    expect(lost.puts()).toEqual([]);
    const bad = rig(200, () => Promise.resolve({ serverUrl: "not an address", token: "tok" }));
    bad.relay.received(bad.page, save());
    await vi.advanceTimersByTimeAsync(0);
    expect(bad.saved()).toEqual([{ kind: "tagSaved", ask: 3, ok: false }]);
    expect(bad.puts()).toEqual([]);
  });

  it("says it is not saved when no way to reach the server was set up", async () => {
    const relay = new DraftRelay({
      loadSettings: () => Promise.resolve(SETTINGS),
      openSettings: () => undefined,
    });
    const posted: unknown[] = [];
    const page = { postMessage: (m: unknown) => posted.push(m), disconnect() {} };
    relay.connected(page);
    relay.received(page, save());
    await vi.advanceTimersByTimeAsync(0);
    expect(posted).toContainEqual({ kind: "tagSaved", ask: 3, ok: false });
  });

  it("writes nothing for a save it refuses, and answers nothing", async () => {
    const r = rig();
    r.relay.received(r.page, save({}, { playerId: "espn:1" }));
    await vi.advanceTimersByTimeAsync(0);
    expect(r.puts()).toEqual([]);
    expect(r.saved()).toEqual([]);
  });

  it("gives up on a server that never answers, so the star does not wait for ever", async () => {
    const relay = new DraftRelay({
      loadSettings: () => Promise.resolve(SETTINGS),
      openSettings: () => undefined,
      fetchTags: (_url, init) =>
        new Promise((_resolve, reject) => {
          init.signal.addEventListener("abort", () => reject(new Error("aborted")));
        }),
    });
    const posted: unknown[] = [];
    const page = { postMessage: (m: unknown) => posted.push(m), disconnect() {} };
    relay.connected(page);
    relay.received(page, save());
    await vi.advanceTimersByTimeAsync(TAGS_TIMEOUT_MS - 1);
    expect(posted.some((m) => (m as { kind: string }).kind === "tagSaved")).toBe(false);
    await vi.advanceTimersByTimeAsync(2);
    expect(posted).toContainEqual({ kind: "tagSaved", ask: 3, ok: false });
  });

  it("says nothing to a page that has gone", async () => {
    const r = rig();
    r.relay.received(r.page, save());
    r.relay.disconnected(r.page);
    await vi.advanceTimersByTimeAsync(0);
    expect(r.saved()).toEqual([]);
  });

  it("answers each save with its own number", async () => {
    const r = rig();
    r.relay.received(r.page, save({ ask: 1 }));
    r.relay.received(r.page, save({ ask: 2 }, { playerId: "sleeper:77", tag: null, note: "" }));
    await vi.advanceTimersByTimeAsync(0);
    expect(r.saved()).toEqual([
      { kind: "tagSaved", ask: 1, ok: true },
      { kind: "tagSaved", ask: 2, ok: true },
    ]);
  });
});

describe("the page's side of a save", () => {
  it("gives each save its number and its own answer", async () => {
    const saves = new Saves();
    const asked: number[] = [];
    const first = saves.ask((ask) => asked.push(ask) > 0);
    const second = saves.ask((ask) => asked.push(ask) > 0);
    expect(asked).toEqual([1, 2]);
    saves.answer(2, true);
    saves.answer(1, false);
    expect(await first).toBe(false);
    expect(await second).toBe(true);
  });

  it("is a failed save when there is nobody to ask", async () => {
    expect(await new Saves().ask(() => false)).toBe(false);
  });

  it("is a failed save when no answer comes in time", async () => {
    const saves = new Saves();
    let done: boolean | null = null;
    void saves.ask(() => true).then((ok) => (done = ok));
    await vi.advanceTimersByTimeAsync(TAGS_TIMEOUT_MS + 999);
    expect(done).toBeNull();
    await vi.advanceTimersByTimeAsync(2);
    expect(done).toBe(false);
  });

  it("fails every save still waiting when the worker goes away", async () => {
    const saves = new Saves();
    const first = saves.ask(() => true);
    const second = saves.ask(() => true);
    saves.answer(1, true);
    saves.lost();
    expect(await first).toBe(true);
    expect(await second).toBe(false);
    saves.lost(); // nothing waiting: nothing happens
  });

  it("takes the first answer and passes over a second, or one nobody asked for", async () => {
    const saves = new Saves();
    const asked = saves.ask(() => true);
    saves.answer(1, true);
    saves.answer(1, false);
    saves.answer(99, true);
    expect(await asked).toBe(true);
  });
});
