import { readdirSync, readFileSync, existsSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { describe, expect, it, vi } from "vitest";

import {
  AGREE_FIRST,
  agree,
  agreed,
  ASK_AGAIN_MS,
  askAgreed,
  CONSENT_KEY,
  CONSENT_MESSAGE,
  CONSENT_VERSION,
  consentMessage,
  hasAgreed,
  whenAgreed,
  withdraw,
} from "../src/extension/consent";
import { classifySend, noteView } from "../src/extension/espn-league-note";
import { sendSnapshot, type SnapshotMessage } from "../src/extension/espn-league";
import {
  DEFAULT_SERVER_URL,
  loadServerSettings,
  serverFor,
  type ServerSettings,
} from "../src/extension/settings";
import { FakeStorage } from "./helpers";

const SIGNED_IN: ServerSettings = { serverUrl: DEFAULT_SERVER_URL, token: "ots_x" };

describe("what is kept", () => {
  it("counts only an agreement to the current version", async () => {
    const store = new FakeStorage();
    expect(await agreed(store)).toBe(false);
    await agree(store, 123);
    expect(store.data[CONSENT_KEY]).toEqual({ version: CONSENT_VERSION, at: 123 });
    expect(await agreed(store)).toBe(true);
    await withdraw(store);
    expect(await agreed(store)).toBe(false);
    for (const kept of [undefined, null, true, {}, { version: CONSENT_VERSION - 1 }])
      expect(hasAgreed(kept)).toBe(false);
  });
});

describe("the one gate every send goes through", () => {
  it("refuses a kept sign-in until the person has agreed", async () => {
    const store = new FakeStorage();
    store.data = { ...SIGNED_IN };
    expect(serverFor(await loadServerSettings(store))).toEqual({
      ok: false,
      problem: AGREE_FIRST,
    });
    await agree(store, 1);
    expect(serverFor(await loadServerSettings(store))).toMatchObject({ ok: true });
  });

  it("refuses a server of one's own too", () => {
    const own = { serverUrl: "http://127.0.0.1:8000", token: "", agreed: false };
    expect(serverFor(own)).toEqual({ ok: false, problem: AGREE_FIRST });
  });

  it("shows on an ESPN league page as the step that is left", async () => {
    const message = { kind: "x", leagueId: "1", snapshot: {} } as unknown as SnapshotMessage;
    const post = vi.fn();
    const result = await sendSnapshot({ ok: false, problem: AGREE_FIRST }, message, post);
    expect(post).not.toHaveBeenCalled();
    expect(classifySend(result)).toBe("agree");
    expect(noteView("agree")).toMatchObject({
      title: "One step left",
      action: { run: "settings" },
    });
  });
});

describe("a page waiting for the agreement", () => {
  it("asks the worker, and takes no answer as no", async () => {
    const send = vi.fn(() => Promise.resolve<unknown>({ agreed: true }));
    expect(await askAgreed(send)).toBe(true);
    expect(send).toHaveBeenCalledWith({ kind: CONSENT_MESSAGE, action: "ask" });
    expect(await askAgreed(() => Promise.resolve(undefined))).toBe(false);
    expect(await askAgreed(() => Promise.reject(new Error("reloaded")))).toBe(false);
  });

  it("reads its own two messages and no others", () => {
    expect(consentMessage({ kind: CONSENT_MESSAGE, action: "open" })).not.toBeNull();
    expect(consentMessage({ kind: CONSENT_MESSAGE, action: "agree" })).toBeNull();
    expect(consentMessage({ kind: "other", action: "ask" })).toBeNull();
    expect(consentMessage(null)).toBeNull();
  });

  it("starts nothing until the person has agreed, then starts once without a reload", async () => {
    let answer = false;
    const start = vi.fn();
    const waiting = vi.fn();
    const later: (() => void)[] = [];
    await whenAgreed({
      ask: () => Promise.resolve(answer),
      start,
      waiting,
      setTimeout: (callback, ms) => {
        expect(ms).toBe(ASK_AGAIN_MS);
        later.push(callback);
      },
    });
    expect(start).not.toHaveBeenCalled();
    expect(waiting).toHaveBeenCalledTimes(1);
    answer = true;
    later.shift()?.();
    await vi.waitFor(() => expect(start).toHaveBeenCalledTimes(1));
    expect(later).toEqual([]);
  });
});

/** Every file the extension's scripts are built from, following their imports. */
function extensionSources(): string[] {
  const folder = resolve("src/extension");
  const queue = readdirSync(folder)
    .filter((name) => /\.tsx?$/.test(name))
    .map((name) => join(folder, name));
  const seen = new Set<string>(queue);
  for (let file = queue.pop(); file !== undefined; file = queue.pop()) {
    for (const [, path] of readFileSync(file, "utf8").matchAll(/from "(\.[^"]+)"/g)) {
      const base = resolve(dirname(file), path as string);
      const found = [`${base}.ts`, `${base}.tsx`, base].find((p) => existsSync(p));
      if (found === undefined || seen.has(found)) continue;
      seen.add(found);
      queue.push(found);
    }
  }
  return [...seen];
}

describe("what the version covers", () => {
  // A route that is not here means something new may be read or sent. Decide whether it
  // is: if so, raise CONSENT_VERSION, and change the step on the settings page, the
  // privacy page, docs/DATA_MAP.md and the store text. Then list it here.
  const ROUTES_AT_VERSION_1: readonly string[] = [
    "/api/v1/access",
    "/api/v1/board/notes",
    "/api/v1/espn/feeds",
    "/api/v1/espn/feeds/{}",
    "/api/v1/espn/feeds/{}/frames",
    "/api/v1/espn/feeds/{}/goodbye",
    "/api/v1/espn/leagues/{}/share",
    "/api/v1/espn/leagues/{}/{}",
    // Named by shared code; the extension itself never asks for it.
    "/api/v1/nfl/byes",
    // A fault of the panel, and that a picture was shared: the settings page's step says so.
    "/api/v1/page-errors",
    "/api/v1/sleeper/drafts/{}",
    "/api/v1/sleeper/drafts/{}/feed",
    // The panel's search further down the board, in the draft already followed.
    "/api/v1/sleeper/drafts/{}/find",
    "/api/v1/usage/shared",
    "/auth/extension/token",
    "/auth/google/start",
    "/auth/me",
    "/auth/signout",
    "/healthz",
  ];

  // What has a yes of its own: a lineup change needs the note agreed to on the Lineup page, the
  // box on the settings page and Chrome's own question, then a tap for every change (#2010).
  const ROUTES_WITH_THEIR_OWN_YES: readonly string[] = [
    "/api/v1/espn/leagues/{}/lineup/orders/{}{}",
    // Names the leagues it may change, for one the person ordered from their phone. The same box
    // says so (#2011).
    "/api/v1/espn/lineup-orders/next",
  ];

  it("lists every server route the extension's code names", () => {
    const routes = new Set<string>();
    for (const file of extensionSources()) {
      const code = readFileSync(file, "utf8").replace(/^\s*(?:\/\*\*?|\*|\/\/).*$/gm, "");
      for (const [, route] of code.matchAll(/[`"'}](\/(?:api\/v1|auth|healthz)[^`"'?\s]*)/g))
        routes.add((route as string).replace(/\$\{[^}]*\}/g, "{}"));
    }
    expect([...routes].sort()).toEqual(
      [...ROUTES_AT_VERSION_1, ...ROUTES_WITH_THEIR_OWN_YES].sort(),
    );
    expect(CONSENT_VERSION).toBe(1);
  });
});
