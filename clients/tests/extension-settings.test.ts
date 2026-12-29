import { describe, expect, it, vi } from "vitest";

import { createHash, randomBytes } from "node:crypto";

import {
  save,
  serverPageHref,
  signIn,
  signOut,
  testConnection,
  TEST_TIMEOUT_MS,
  type OptionsDeps,
  type SignInDeps,
} from "../src/extension/options-logic";
import { readToWorker } from "../src/extension/protocol";
import {
  checkServerUrl,
  DEFAULT_SERVER_URL,
  loadPanelMemory,
  parsePanelTheme,
  rememberTheme,
  loadServerSettings,
  rememberCollapsed,
  rememberSlot,
  forgetSlot,
  saveServerSettings,
  serverFor,
  SIGN_IN_FIRST,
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

describe("the privacy link", () => {
  const privacyHref = (url: string): string => serverPageHref(url, "/app/privacy/");
  it("points at the notice of the server in use, or Handcuff's own", () => {
    expect(privacyHref(DEFAULT_SERVER_URL)).toBe(`${DEFAULT_SERVER_URL}/app/privacy/`);
    expect(privacyHref("https://mine.example/base/")).toBe(
      "https://mine.example/base/app/privacy/",
    );
    expect(privacyHref("http://127.0.0.1:8000")).toBe("http://127.0.0.1:8000/app/privacy/");
    expect(privacyHref("javascript:alert(1)")).toBe(`${DEFAULT_SERVER_URL}/app/privacy/`);
    expect(privacyHref("")).toBe(`${DEFAULT_SERVER_URL}/app/privacy/`);
  });
});

describe("where the extension connects", () => {
  it("needs a sign-in for Handcuff's own server, but not for a server of one's own", () => {
    expect(serverFor({ serverUrl: DEFAULT_SERVER_URL, token: "" })).toEqual({
      ok: false,
      problem: SIGN_IN_FIRST,
    });
    expect(serverFor({ serverUrl: `${DEFAULT_SERVER_URL}/`, token: "ots_x" })).toEqual({
      ok: true,
      url: DEFAULT_SERVER_URL,
    });
    expect(serverFor({ serverUrl: "http://127.0.0.1:8000", token: "" })).toEqual({
      ok: true,
      url: "http://127.0.0.1:8000",
    });
    expect(serverFor({ serverUrl: "", token: "x" })).toMatchObject({ ok: false });
    expect(serverFor({ serverUrl: "http://example.test", token: "x" })).toMatchObject({
      ok: false,
    });
  });
});

describe("what is remembered", () => {
  it("round-trips the server settings and reads nonsense as empty", async () => {
    const storage = new FakeStorage();
    const nothing = { serverUrl: DEFAULT_SERVER_URL, token: "", signedInAs: "", agreed: false };
    expect(await loadServerSettings(storage)).toEqual(nothing);
    await saveServerSettings(storage, { serverUrl: "https://example.test", token: "  abc  " });
    expect(await loadServerSettings(storage)).toEqual({
      serverUrl: "https://example.test",
      token: "abc",
      signedInAs: "",
      agreed: false,
    });
    storage.data = { serverUrl: 5, token: null, signedInAs: 7 };
    expect(await loadServerSettings(storage)).toEqual(nothing);
    storage.data = { serverUrl: "  " };
    expect((await loadServerSettings(storage)).serverUrl).toBe(DEFAULT_SERVER_URL);
  });

  it("remembers the manager beside the column, and drops it with the team", async () => {
    const storage = new FakeStorage();
    await rememberSlot(storage, "12", 3, "mgr-a");
    await rememberSlot(storage, "13", 4);
    expect(await loadPanelMemory(storage)).toEqual({
      slots: { "12": 3, "13": 4 },
      managers: { "12": "mgr-a" },
      collapsed: false,
      theme: "device",
    });
    await rememberSlot(storage, "12", 5); // chosen by hand: the old manager goes
    expect((await loadPanelMemory(storage)).managers).toEqual({});
    await rememberSlot(storage, "12", 5, "mgr-b");
    await forgetSlot(storage, "12");
    expect(await loadPanelMemory(storage)).toEqual({
      slots: { "13": 4 },
      managers: {},
      collapsed: false,
      theme: "device",
    });
    storage.data.managers = { "13": 7, "99": "orphan", x: "y" };
    expect((await loadPanelMemory(storage)).managers).toEqual({});
  });

  it("remembers a team per draft, the newest fifty, and ignores what is not a team", async () => {
    const storage = new FakeStorage();
    expect(await loadPanelMemory(storage)).toEqual({
      slots: {},
      managers: {},
      collapsed: false,
      theme: "device",
    });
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
      managers: {},
      collapsed: false,
      theme: "device",
    });
    storage.data = { slots: "nope" };
    expect((await loadPanelMemory(storage)).slots).toEqual({});
  });

  it("remembers the panel's colours: light, dark, or the device's; anything else is the device's", async () => {
    const storage = new FakeStorage();
    expect((await loadPanelMemory(storage)).theme).toBe("device");
    await rememberTheme(storage, "dark");
    expect(storage.data.theme).toBe("dark");
    expect((await loadPanelMemory(storage)).theme).toBe("dark");
    await rememberTheme(storage, "light");
    expect((await loadPanelMemory(storage)).theme).toBe("light");
    await rememberTheme(storage, "device");
    expect((await loadPanelMemory(storage)).theme).toBe("device");
    for (const odd of ["blue", "", 7, null, { theme: "dark" }]) {
      storage.data = { theme: odd };
      expect((await loadPanelMemory(storage)).theme).toBe("device");
    }
    expect(parsePanelTheme("LIGHT")).toBe("device");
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
    for (const kind of ["retry", "openSettings", "ping", "pickSeen", "blockSeen", "draftSeen"])
      expect(readToWorker({ kind })).toEqual({ kind });
  });

  it("reads a request to go on by hand only for a followable draft and a real team", () => {
    const feed = `espn-${"ab12".repeat(8)}`;
    expect(readToWorker({ kind: "openPractice", draftId: "1180000000000000990", slot: 3 })).toEqual(
      {
        kind: "openPractice",
        draftId: "1180000000000000990",
        slot: 3,
      },
    );
    expect(readToWorker({ kind: "openPractice", draftId: feed, slot: 12, extra: 1 })).toEqual({
      kind: "openPractice",
      draftId: feed,
      slot: 12,
    });
    for (const bad of [
      { draftId: "../x", slot: 1 },
      { draftId: feed, slot: 0 },
      { draftId: feed, slot: 65 },
      { draftId: feed, slot: "3" },
      { draftId: 7, slot: 3 },
      { slot: 3 },
    ]) {
      expect(readToWorker({ kind: "openPractice", ...bad })).toBeNull();
    }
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
      fetch: vi.fn(() =>
        Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({}) }),
      ),
      ...extra,
    } as OptionsDeps & { storage: FakeStorage };
  }

  it("saves a good address after the browser allowed it", async () => {
    const d = deps();
    expect(await save(d, "https://example.test/", " tok ")).toMatchObject({ kind: "good" });
    expect(d.requestOrigin).toHaveBeenCalledWith("https://example.test/*");
    expect(d.storage.data).toEqual({
      serverUrl: "https://example.test",
      token: "tok",
      signedInAs: "",
    });
  });

  it("uses Handcuff's own server when no address is given", async () => {
    const d = deps();
    expect(await save(d, "  ", "")).toMatchObject({ kind: "good" });
    expect(d.requestOrigin).toHaveBeenCalledWith(`${DEFAULT_SERVER_URL}/*`);
    expect(d.storage.data.serverUrl).toBe(DEFAULT_SERVER_URL);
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
        deps({
          fetch: () => Promise.resolve({ ok: false, status: 502, json: () => Promise.resolve({}) }),
        }),
        "https://example.test",
      ),
    ).toEqual({
      kind: "bad",
      text: "We're switched off or restarting. Your league is fine. Try again in a few minutes.",
    });
    expect(
      (
        await testConnection(
          deps({ fetch: () => Promise.reject(new Error("refused")) }),
          "https://example.test",
        )
      ).text,
    ).toMatch(/We can't connect/);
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

describe("signing in with Google", () => {
  const REDIRECT = "https://cjmjobcinpmnllffdhhbledmoggcebai.chromiumapp.org/signin";
  const SESSION = `ots_${"a".repeat(43)}`;

  interface Rig extends SignInDeps {
    storage: FakeStorage;
    started: string[];
    posts: {
      url: string;
      body?: string | undefined;
      headers?: Record<string, string> | undefined;
    }[];
  }

  /** `end(startUrl)`: the address Google's window ends at. */
  function rig(
    end: (start: URL) => string | Promise<string>,
    tokenAnswer: { ok: boolean; status: number; body: unknown } = {
      ok: true,
      status: 200,
      body: { token: SESSION, email: "friend@example.com", expiresInDays: 30 },
    },
  ): Rig {
    const made: Rig = {
      storage: new FakeStorage(),
      started: [],
      posts: [],
      requestOrigin: vi.fn(() => Promise.resolve(true)),
      hasOrigin: vi.fn(() => Promise.resolve(true)),
      redirectUrl: (path) => `https://cjmjobcinpmnllffdhhbledmoggcebai.chromiumapp.org/${path}`,
      launchWebAuthFlow: async (url) => {
        made.started.push(url);
        return end(new URL(url));
      },
      randomBytes: (count) => new Uint8Array(randomBytes(count)),
      sha256: (data) => {
        const digest = createHash("sha256").update(data).digest();
        return Promise.resolve(digest.buffer.slice(digest.byteOffset, digest.byteOffset + 32));
      },
      fetch: vi.fn((url: string, init: { body?: string; headers?: Record<string, string> }) => {
        made.posts.push({ url, body: init.body, headers: init.headers });
        return Promise.resolve({
          ok: tokenAnswer.ok,
          status: tokenAnswer.status,
          json: () => Promise.resolve(tokenAnswer.body),
        });
      }),
    };
    return made;
  }

  const back = (start: URL, query: Record<string, string>): string =>
    `${REDIRECT}?${new URLSearchParams({ state: start.searchParams.get("state") ?? "", ...query })}`;

  it("signs in through the server and keeps the session, never shown", async () => {
    const d = rig((start) => back(start, { code: "one-use-code" }));
    expect(await signIn(d)).toEqual({
      kind: "good",
      text: "Signed in as friend@example.com. Open a draft page to see the panel.",
    });
    const start = new URL(d.started[0] ?? "");
    expect(`${start.origin}${start.pathname}`).toBe(`${DEFAULT_SERVER_URL}/auth/google/start`);
    expect(start.searchParams.get("client")).toBe("extension");
    expect(start.searchParams.get("redirect_uri")).toBe(REDIRECT);
    expect(start.searchParams.get("code_challenge")).toMatch(/^[A-Za-z0-9_-]{43}$/);
    const sent = JSON.parse(d.posts[0]?.body ?? "{}") as { code: string; verifier: string };
    expect(d.posts[0]?.url).toBe(`${DEFAULT_SERVER_URL}/auth/extension/token`);
    expect(sent.code).toBe("one-use-code");
    // The verifier sent is the one whose hash started the sign-in.
    const hashed = createHash("sha256").update(sent.verifier).digest("base64url");
    expect(hashed).toBe(start.searchParams.get("code_challenge"));
    expect(d.storage.data).toEqual({
      serverUrl: DEFAULT_SERVER_URL,
      token: SESSION,
      signedInAs: "friend@example.com",
    });
  });

  it.each([
    [{ error: "not_invited" }, /not on the invite list/],
    [{ error: "full" }, /full right now and not taking new people/],
    [{ error: "full_today" }, /full right now\. Try again tomorrow/],
    [{ error: "made_today" }, /account was deleted today/],
    [{ error: "disabled" }, /turned off/],
    [{ error: "cancelled" }, /cancelled/],
    [{ error: "something" }, /did not finish/],
    [{}, /did not finish/],
  ])("explains a sign-in that ends with %j", async (query, problem) => {
    const d = rig((start) => back(start, query));
    expect((await signIn(d)).text).toMatch(problem);
    expect(d.posts).toEqual([]);
    expect(d.storage.data).toEqual({});
  });

  it("ignores an ending with another sign-in's state or at another address", async () => {
    for (const ending of [
      () => `${REDIRECT}?state=someone-elses&code=x`,
      (start: URL) => `https://evil.example/?state=${start.searchParams.get("state")}&code=x`,
      () => "not an address",
    ]) {
      const d = rig(ending);
      expect((await signIn(d)).text).toMatch(/unexpected|did not finish/);
      expect(d.posts).toEqual([]);
    }
  });

  it("says so when the window is closed or the server refuses", async () => {
    const closed = rig(() => Promise.reject(new Error("The user did not approve access.")));
    expect((await signIn(closed)).text).toMatch(/closed/);
    const refused = rig((start) => back(start, { code: "c" }), {
      ok: false,
      status: 401,
      body: {},
    });
    expect((await signIn(refused)).text).toMatch(/refused/);
    const odd = rig((start) => back(start, { code: "c" }), { ok: true, status: 200, body: [] });
    expect((await signIn(odd)).text).toMatch(/could not be read/);
    for (const d of [closed, refused, odd]) expect(d.storage.data).toEqual({});
  });

  it("asks for a server the extension may not reach to be saved first", async () => {
    const d = rig((start) => back(start, { code: "c" }));
    d.storage.data = { serverUrl: "https://elsewhere.example" };
    (d as { hasOrigin: SignInDeps["hasOrigin"] }).hasOrigin = () => Promise.resolve(false);
    expect((await signIn(d)).text).toMatch(/Save its address/);
    expect(d.started).toEqual([]);
  });

  it("signs out at the server and forgets the session even if the server is away", async () => {
    const d = rig(() => "");
    d.storage.data = { serverUrl: DEFAULT_SERVER_URL, token: SESSION, signedInAs: "a@b.com" };
    expect(await signOut(d)).toEqual({ kind: "good", text: "Signed out." });
    expect(d.posts[0]).toMatchObject({
      url: `${DEFAULT_SERVER_URL}/auth/signout`,
      headers: { Authorization: `Bearer ${SESSION}` },
    });
    expect(d.storage.data).toMatchObject({ token: "", signedInAs: "" });
    const away = rig(() => "");
    (away as { fetch: OptionsDeps["fetch"] }).fetch = () => Promise.reject(new Error("offline"));
    away.storage.data = { token: SESSION, signedInAs: "a@b.com" };
    expect((await signOut(away)).kind).toBe("good");
    expect(away.storage.data).toMatchObject({ token: "", signedInAs: "" });
  });
});

describe("Save while signed in with Google (#1269)", () => {
  const SESSION = `ots_${"s".repeat(43)}`;
  const EMAIL = "sam@example.test";
  function signedIn() {
    const storage = new FakeStorage();
    storage.data = { serverUrl: DEFAULT_SERVER_URL, token: SESSION, signedInAs: EMAIL };
    const fetch = vi.fn<OptionsDeps["fetch"]>(() =>
      Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({}) }),
    );
    const deps: OptionsDeps = { storage, requestOrigin: () => Promise.resolve(true), fetch };
    return { deps, storage, fetch };
  }
  const endedAt = (url: string) => [
    `${url}/auth/signout`,
    expect.objectContaining({ method: "POST", headers: { Authorization: `Bearer ${SESSION}` } }),
  ];

  it("keeps the sign-in when nothing was typed for the same server", async () => {
    const { deps, storage, fetch } = signedIn();
    const before = { ...storage.data };
    expect(await save(deps, "", "  ")).toEqual({
      kind: "good",
      text: `Nothing to save: you're signed in as ${EMAIL}.`,
    });
    expect(storage.data).toEqual(before);
    expect(fetch).not.toHaveBeenCalled();
  });

  it("signs out, ending the old session, when the server changes", async () => {
    const { deps, storage, fetch } = signedIn();
    expect(await save(deps, "https://example.test", "")).toEqual({
      kind: "good",
      text: "Saved. You're signed out: sign in on this server.",
    });
    expect(fetch.mock.calls).toEqual([endedAt(DEFAULT_SERVER_URL)]);
    expect(storage.data).toEqual({
      serverUrl: "https://example.test",
      token: "",
      signedInAs: "",
    });
  });

  it("ends the old session when a typed key replaces the sign-in", async () => {
    const { deps, storage, fetch } = signedIn();
    expect(await save(deps, "", "otc_typed")).toEqual({ kind: "good", text: "Saved." });
    expect(fetch.mock.calls).toEqual([endedAt(DEFAULT_SERVER_URL)]);
    expect(storage.data).toMatchObject({ token: "otc_typed", signedInAs: "" });
  });

  it("changes nothing at all when the new server's permission is refused", async () => {
    const { deps, storage, fetch } = signedIn();
    const refused = { ...deps, requestOrigin: () => Promise.resolve(false) };
    expect((await save(refused, "https://example.test", "")).kind).toBe("bad");
    expect(fetch).not.toHaveBeenCalled();
    expect(storage.data).toMatchObject({ token: SESSION, signedInAs: EMAIL });
  });
});
