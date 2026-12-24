/** A new person's first steps: the setup check, and what the settings page says about
 * why it was opened. */
import { describe, expect, it, vi } from "vitest";

import {
  checkSetup,
  googleOffered,
  serverPageHref,
  TEST_TIMEOUT_MS,
  type Answer,
  type OptionsDeps,
} from "../src/extension/options-logic";
import { hintForPage, hintText, readHint, type PageHint } from "../src/extension/page-hint";
import { DEFAULT_SERVER_URL, SIGN_IN_FIRST } from "../src/extension/settings";
import { FakeStorage } from "./helpers";

const KEY = `otc_${"k".repeat(43)}`;

function answer(status: number, body: unknown = {}): Answer {
  return { ok: status >= 200 && status < 300, status, json: () => Promise.resolve(body) };
}

interface Rig extends OptionsDeps {
  fetch: OptionsDeps["fetch"];
  calls: { url: string; headers: Record<string, string> | undefined }[];
}

/** A server whose health page answers `health` and whose key check answers `access`. */
function rig(
  health: number | Error,
  access: number | Error = 200,
  body: unknown = { detail: "refused" },
): Rig {
  const calls: Rig["calls"] = [];
  return {
    calls,
    storage: new FakeStorage(),
    requestOrigin: () => Promise.resolve(true),
    fetch: (url, init) => {
      calls.push({ url, headers: init.headers });
      const said = url.endsWith("/healthz") ? health : access;
      return said instanceof Error ? Promise.reject(said) : Promise.resolve(answer(said, body));
    },
  };
}

describe("checking the setup", () => {
  it("is ready when the server answers and lets the key in, and names the account", async () => {
    const d = rig(200, 200, { account: "jake", version: "0.1.0" });
    expect(await checkSetup(d, DEFAULT_SERVER_URL, ` ${KEY} `, false)).toEqual({
      kind: "good",
      text: "Ready. Connected as jake. Open a draft room to see the panel, or in the season your ESPN league page (Sleeper: the website).",
      ready: true,
    });
    expect(d.calls).toEqual([
      { url: `${DEFAULT_SERVER_URL}/healthz`, headers: undefined },
      { url: `${DEFAULT_SERVER_URL}/api/v1/access`, headers: { Authorization: `Bearer ${KEY}` } },
    ]);
  });

  it("is ready without an account name for the shared token", async () => {
    const result = await checkSetup(rig(200, 200, { account: null }), "", KEY, false);
    expect(result).toMatchObject({ kind: "good", ready: true });
    expect(result.text).toMatch(/^Ready\. The server answered and let you in/);
  });

  it("asks for a sign-in on OnTheClock's own server before asking it anything else", async () => {
    const d = rig(200);
    const result = await checkSetup(d, DEFAULT_SERVER_URL, "  ", false);
    expect(result).toMatchObject({ kind: "bad", ready: false });
    expect(result.text).toMatch(/not signed in yet/);
    expect(d.calls).toHaveLength(1);
  });

  it("asks a server of one's own without a key (a local server may have none)", async () => {
    const d = rig(200, 200);
    expect(await checkSetup(d, "http://127.0.0.1:8000", "", false)).toMatchObject({ ready: true });
    expect(d.calls[1]).toEqual({ url: "http://127.0.0.1:8000/api/v1/access", headers: {} });
  });

  it.each<[string, string, boolean, RegExp]>([
    ["a wrong key", KEY, false, /didn't accept that access key\. Check you copied all of it/],
    ["something that is not a key", "hunter2", false, /Access keys start with otc_/],
    ["an ended sign-in", `ots_${"s".repeat(43)}`, true, /sign-in has ended.*sign in again/],
  ])("says what to do about %s", async (_name, key, signedIn, expected) => {
    for (const status of [401, 403]) {
      const result = await checkSetup(rig(200, status), DEFAULT_SERVER_URL, key, signedIn);
      expect(result).toMatchObject({ kind: "bad", ready: false });
      expect(result.text).toMatch(expected);
    }
  });

  it.each<[string, number | Error, number | Error, RegExp]>([
    ["no network", new Error("offline"), 200, /Can't reach the server\. Check this computer's/],
    ["a server in trouble", 502, 200, /having trouble \(error 502\)/],
    ["the key check failing", 200, new Error("reset"), /Can't reach the server/],
    ["too many tries", 200, 429, /Too many tries.*Wait a minute/],
    ["a server that lets nobody in", 200, 503, /isn't letting anyone in yet/],
    ["an unexpected answer", 200, 500, /having trouble \(error 500\)/],
  ])("explains %s", async (_name, health, access, expected) => {
    const result = await checkSetup(rig(health, access), DEFAULT_SERVER_URL, KEY, false);
    expect(result).toMatchObject({ kind: "bad", ready: false });
    expect(result.text).toMatch(expected);
  });

  it("lets an older server without the key check by, and says the panel will tell", async () => {
    const result = await checkSetup(rig(200, 404), DEFAULT_SERVER_URL, KEY, false);
    expect(result).toMatchObject({ kind: "good", ready: true });
    expect(result.text).toMatch(/older version/);
  });

  it("reads an answer it can't parse as no account name", async () => {
    const d = rig(200);
    d.fetch = (url) =>
      Promise.resolve(
        url.endsWith("/healthz")
          ? answer(200)
          : { ok: true, status: 200, json: () => Promise.reject(new Error("not json")) },
      );
    expect((await checkSetup(d, DEFAULT_SERVER_URL, KEY, false)).text).toMatch(/let you in/);
  });

  it("refuses an address it would never use, without asking anything", async () => {
    const d = rig(200);
    const result = await checkSetup(d, "http://example.test", KEY, false);
    expect(result).toMatchObject({ kind: "bad", ready: false });
    expect(d.calls).toEqual([]);
  });

  it("gives up on a key check that never answers", async () => {
    vi.useFakeTimers();
    try {
      const d = rig(200);
      d.fetch = (url, init) =>
        url.endsWith("/healthz")
          ? Promise.resolve(answer(200))
          : new Promise((_resolve, reject) =>
              init.signal.addEventListener("abort", () => reject(new Error("aborted"))),
            );
      const pending = checkSetup(d, DEFAULT_SERVER_URL, KEY, false);
      await vi.advanceTimersByTimeAsync(TEST_TIMEOUT_MS);
      expect(await pending).toEqual({
        kind: "bad",
        text: "The server did not answer in time.",
        ready: false,
      });
      expect(vi.getTimerCount()).toBe(0);
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("the settings page's links", () => {
  it("point at the server in use, or OnTheClock's own", () => {
    expect(serverPageHref(DEFAULT_SERVER_URL, "/app/guide/")).toBe(
      `${DEFAULT_SERVER_URL}/app/guide/`,
    );
    expect(serverPageHref("http://127.0.0.1:8000", "/app/")).toBe("http://127.0.0.1:8000/app/");
    expect(serverPageHref("javascript:alert(1)", "/app/guide/")).toBe(
      `${DEFAULT_SERVER_URL}/app/guide/`,
    );
  });
});

describe("why the settings page was opened", () => {
  it.each<[string | undefined, PageHint]>([
    ["https://sleeper.com/draft/nfl/1180000000000000000", "draft"],
    ["https://sleeper.app/draft/nfl/123/", "draft"],
    ["https://fantasy.espn.com/football/draft?leagueId=123&seasonId=2027&teamId=4", "draft"],
    ["https://sleeper.com/leagues/123/team", "sleeper"],
    ["https://sleeper.com/draft/nfl/", "sleeper"],
    ["https://fantasy.espn.com/football/team?leagueId=123", "espn-league"],
    ["https://fantasy.espn.com/football/clubhouse", "espn"],
    ["https://fantasy.espn.com/football/draft", "espn"],
    ["https://fantasy.espn.com.evil.test/football/draft?leagueId=1", "other"],
    ["https://www.google.com/", "other"],
    ["chrome://extensions/", "other"],
    ["not a url", "other"],
    ["", "other"],
    [undefined, "other"],
  ])("calls %j a %s page", (href, kind) => {
    expect(hintForPage(href)).toBe(kind);
  });

  it("reads back only a hint it knows", () => {
    for (const hint of ["welcome", "draft", "sleeper", "espn-league", "espn", "other"] as const)
      expect(readHint(hint)).toBe(hint);
    for (const junk of [undefined, null, "", "Welcome", 3, { hint: "draft" }])
      expect(readHint(junk)).toBeNull();
  });

  it("has words for every hint, and points a wrong page at the right one", () => {
    for (const hint of ["welcome", "draft", "sleeper", "espn-league", "espn", "other"] as const) {
      const text = hintText(hint);
      expect(text.title.length).toBeGreaterThan(5);
      expect(text.lines.length).toBeGreaterThan(0);
    }
    expect(hintText("sleeper").lines.join(" ")).toMatch(/sleeper\.com\/draft\/nfl\//);
    expect(hintText("espn").lines.join(" ")).toMatch(/fantasy\.espn\.com\/football\/draft/);
    expect(hintText("welcome").lines.join(" ")).toMatch(/sign in/);
  });
});

describe("a server without Sign in with Google", () => {
  /** A server whose `/auth/me` answers `status` with `body`, or throws. */
  function meRig(status: number | Error, body: unknown = {}): Rig {
    const calls: Rig["calls"] = [];
    return {
      calls,
      storage: new FakeStorage(),
      requestOrigin: () => Promise.resolve(true),
      fetch: (url, init) => {
        calls.push({ url, headers: init.headers });
        return status instanceof Error
          ? Promise.reject(status)
          : Promise.resolve(answer(status, body));
      },
    };
  }

  it.each<[string, number | Error, unknown, boolean | null]>([
    ["says it has Google", 200, { signedIn: false, google: true }, true],
    ["says it has no Google", 200, { signedIn: false, google: false }, false],
    ["is an older server", 404, {}, null],
    ["answers without the field", 200, { signedIn: false }, null],
    ["is offline", new Error("offline"), {}, null],
  ])("is told apart when the server %s", async (_name, status, body, expected) => {
    const d = meRig(status, body);
    expect(await googleOffered(d, "")).toBe(expected);
    expect(d.calls[0]?.url).toBe(`${DEFAULT_SERVER_URL}/auth/me`);
  });

  it("does not ask a server whose address is bad", async () => {
    const d = meRig(200, { google: true });
    expect(await googleOffered(d, "ftp://nope")).toBeNull();
    expect(d.calls).toHaveLength(0);
  });

  it("points the setup check at the access key, not at Google", async () => {
    const result = await checkSetup(rig(200), DEFAULT_SERVER_URL, "", false, false);
    expect(result).toMatchObject({ kind: "bad", ready: false });
    expect(result.text).toMatch(/no access key is saved yet/);
    expect(result.text).toMatch(/in step 1 above/);
    expect(result.text).not.toMatch(/Google/);
  });

  it("still offers Google when the server has it or can't tell", async () => {
    for (const google of [true, null]) {
      const result = await checkSetup(rig(200), DEFAULT_SERVER_URL, "", false, google);
      expect(result.text).toMatch(/Sign in with Google above/);
    }
  });

  it("names the access key in the panel's sign-in-first line", () => {
    expect(SIGN_IN_FIRST).toMatch(/access key/);
  });
});
