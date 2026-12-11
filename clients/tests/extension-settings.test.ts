import { describe, expect, it, vi } from "vitest";

import {
  save,
  testConnection,
  TEST_TIMEOUT_MS,
  type OptionsDeps,
} from "../src/extension/options-logic";
import { readToWorker } from "../src/extension/protocol";
import {
  checkServerUrl,
  loadPanelMemory,
  loadServerSettings,
  rememberCollapsed,
  rememberSlot,
  saveServerSettings,
} from "../src/extension/settings";
import { FakeStorage } from "./helpers";

describe("checkServerUrl", () => {
  it("tidies a good address", () => {
    expect(checkServerUrl("  https://example.test/  ")).toEqual({
      ok: true,
      url: "https://example.test",
      origin: "https://example.test",
    });
    expect(checkServerUrl("https://example.test/otc/")).toMatchObject({
      url: "https://example.test/otc",
    });
    expect(checkServerUrl("http://127.0.0.1:8000")).toMatchObject({
      ok: true,
      origin: "http://127.0.0.1:8000",
    });
    expect(checkServerUrl("http://localhost:8000/")).toMatchObject({ ok: true });
  });

  it.each([
    "",
    "   ",
    "example.test",
    "http://example.test",
    "ftp://example.test",
    "javascript:alert(1)",
    "https://me:secret@example.test",
    "https://example.test/?a=1",
    "https://example.test/#x",
    "http://127.0.0.1.evil.test",
  ])("refuses %j and says why", (text) => {
    const result = checkServerUrl(text);
    expect(result.ok).toBe(false);
    expect(!result.ok && result.problem.length).toBeGreaterThan(10);
  });
});

describe("what is remembered", () => {
  it("round-trips the server settings and reads nonsense as empty", async () => {
    const storage = new FakeStorage();
    expect(await loadServerSettings(storage)).toEqual({ serverUrl: "", token: "" });
    await saveServerSettings(storage, { serverUrl: "https://example.test", token: "  abc  " });
    expect(await loadServerSettings(storage)).toEqual({
      serverUrl: "https://example.test",
      token: "abc",
    });
    storage.data = { serverUrl: 5, token: null };
    expect(await loadServerSettings(storage)).toEqual({ serverUrl: "", token: "" });
  });

  it("remembers a team per draft, the newest fifty, and ignores what is not a team", async () => {
    const storage = new FakeStorage();
    expect(await loadPanelMemory(storage)).toEqual({ slots: {}, collapsed: false });
    for (let i = 1; i <= 55; i += 1) await rememberSlot(storage, String(1000 + i), (i % 12) + 1);
    await rememberSlot(storage, "1010", 5);
    await rememberCollapsed(storage, true);
    const memory = await loadPanelMemory(storage);
    expect(Object.keys(memory.slots)).toHaveLength(50);
    expect(memory.slots["1010"]).toBe(5);
    expect(memory.slots["1001"]).toBeUndefined();
    expect(memory.collapsed).toBe(true);
    storage.data = {
      slots: {
        "12": 3,
        abc: 2,
        "13": 0,
        "14": "7",
        "15": 65,
        "16": 1.5,
        [`espn-${"0a".repeat(16)}`]: 4,
        "espn-123": 4,
      },
      collapsed: "yes",
    };
    expect(await loadPanelMemory(storage)).toEqual({
      slots: { "12": 3, [`espn-${"0a".repeat(16)}`]: 4 },
      collapsed: false,
    });
    storage.data = { slots: "nope" };
    expect((await loadPanelMemory(storage)).slots).toEqual({});
  });
});

describe("messages from a page", () => {
  it("accepts the four things a page may ask", () => {
    expect(readToWorker({ kind: "watch", draftId: "123", slot: 7 })).toEqual({
      kind: "watch",
      draftId: "123",
      slot: 7,
    });
    expect(readToWorker({ kind: "watch", draftId: "123", slot: null, extra: "x" })).toEqual({
      kind: "watch",
      draftId: "123",
      slot: null,
    });
    for (const kind of ["retry", "openSettings", "ping", "pickSeen"])
      expect(readToWorker({ kind })).toEqual({ kind });
  });

  it.each([
    null,
    undefined,
    "watch",
    7,
    [],
    {},
    { kind: "connect" },
    { kind: "watch" },
    { kind: "watch", draftId: 123, slot: 1 },
    { kind: "watch", draftId: "12/../3", slot: 1 },
    { kind: "watch", draftId: "123", slot: 0 },
    { kind: "watch", draftId: "123", slot: "7" },
    { kind: "watch", draftId: "123", slot: 2.5 },
    { kind: "watch", draftId: "123" },
  ])("ignores %j", (value) => {
    expect(readToWorker(value)).toBeNull();
  });
});

describe("the settings page", () => {
  function deps(extra: Partial<OptionsDeps> = {}): OptionsDeps & { storage: FakeStorage } {
    return {
      storage: new FakeStorage(),
      requestOrigin: vi.fn(() => Promise.resolve(true)),
      fetch: vi.fn(() => Promise.resolve({ ok: true, status: 200 })),
      ...extra,
    } as OptionsDeps & { storage: FakeStorage };
  }

  it("saves a good address after the browser allowed it", async () => {
    const d = deps();
    expect(await save(d, "https://example.test/", " tok ")).toMatchObject({ kind: "good" });
    expect(d.requestOrigin).toHaveBeenCalledWith("https://example.test/*");
    expect(d.storage.data).toEqual({ serverUrl: "https://example.test", token: "tok" });
  });

  it("saves nothing for a bad address, a refused permission, or a token that can't be right", async () => {
    const bad = deps();
    expect(await save(bad, "example", "t")).toMatchObject({ kind: "bad" });
    expect(bad.requestOrigin).not.toHaveBeenCalled();
    const refused = deps({ requestOrigin: () => Promise.resolve(false) });
    expect((await save(refused, "https://example.test", "t")).text).toMatch(/not allowed/);
    const threw = deps({ requestOrigin: () => Promise.reject(new Error("no gesture")) });
    expect((await save(threw, "https://example.test", "t")).kind).toBe("bad");
    expect((await save(deps(), "https://example.test", "x".repeat(600))).text).toMatch(/too long/);
    for (const d of [bad, refused, threw]) expect(d.storage.data).toEqual({});
  });

  it("says so when the settings can't be written", async () => {
    const d = deps();
    d.storage.fail = true;
    expect(await save(d, "https://example.test", "t")).toEqual({
      kind: "bad",
      text: "The settings could not be saved.",
    });
  });

  it("tests the server's health page", async () => {
    const d = deps();
    expect(await testConnection(d, "https://example.test/")).toEqual({
      kind: "good",
      text: "The server answered.",
    });
    expect(d.fetch).toHaveBeenCalledWith("https://example.test/healthz", expect.anything());
    expect(
      await testConnection(
        deps({ fetch: () => Promise.resolve({ ok: false, status: 502 }) }),
        "https://example.test",
      ),
    ).toEqual({
      kind: "bad",
      text: "The server answered with an error (502).",
    });
    expect(
      (
        await testConnection(
          deps({ fetch: () => Promise.reject(new Error("refused")) }),
          "https://example.test",
        )
      ).text,
    ).toMatch(/could not be reached/);
    expect((await testConnection(deps(), "nope")).kind).toBe("bad");
  });

  it("gives up on a server that never answers", async () => {
    vi.useFakeTimers();
    try {
      const hangs: OptionsDeps["fetch"] = (_url, init) =>
        new Promise((_resolve, reject) =>
          init.signal.addEventListener("abort", () => reject(new Error("aborted"))),
        );
      const pending = testConnection(deps({ fetch: hangs }), "https://example.test");
      await vi.advanceTimersByTimeAsync(TEST_TIMEOUT_MS);
      expect(await pending).toEqual({ kind: "bad", text: "The server did not answer in time." });
      expect(vi.getTimerCount()).toBe(0);
    } finally {
      vi.useRealTimers();
    }
  });
});
