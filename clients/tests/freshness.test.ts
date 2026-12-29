// @vitest-environment node
/** When the extension says it needs something (freshness.ts), and the fingerprint it
 * compares (scripts/source-fingerprint.mjs). */
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import {
  mkdirSync,
  renameSync,
  cpSync,
  mkdtempSync,
  readFileSync,
  readdirSync,
  rmSync,
  statSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it, vi } from "vitest";

import { buildIdPlugin } from "../scripts/build-id-plugin.mjs";
import { extensionFingerprint } from "../scripts/extension-fingerprint.mjs";
import { sourceFingerprint } from "../scripts/source-fingerprint.mjs";
import {
  ATTENTION_KEY,
  FRESHNESS_ALARM,
  FRESHNESS_MINUTES,
  Freshness,
  NO_KEY,
  OUT_OF_DATE_AFTER_MS,
  REFUSED_KEY,
  STALE_KEY,
  fetchAccessStatus,
  ensureFreshnessAlarm,
  fetchBuildId,
  needVisit,
  onFreshnessAlarm,
  onFreshnessStorage,
  remoteSource,
  type FreshnessDeps,
} from "../src/extension/freshness";
import { DEFAULT_SERVER_URL, serverFor } from "../src/extension/settings";
import {
  AUTH_PROBLEM,
  ENABLED_KEY,
  GONE_PROBLEM,
  STOPPED_BY_PERSON,
  TEAM_PROBLEM,
} from "../src/extension/espn-background-state";

const root = fileURLToPath(new URL("..", import.meta.url));
const A = "a".repeat(64);
const B = "b".repeat(64);
const C = "c".repeat(64);
const HOUR = 3_600_000;

describe("the source fingerprint", () => {
  function copyOfSource(): string {
    const dir = mkdtempSync(join(tmpdir(), "otc-fp-"));
    cpSync(join(root, "src"), join(dir, "src"), { recursive: true });
    cpSync(join(root, "package-lock.json"), join(dir, "package-lock.json"));
    return dir;
  }
  function textFiles(dir: string): string[] {
    return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
      const path = join(dir, entry.name);
      if (entry.isDirectory()) return textFiles(path);
      return /\.(ts|tsx|html)$/.test(path) ? [path] : [];
    });
  }

  it("is the same for the same source, in the same shape every time", () => {
    const first = sourceFingerprint(root);
    expect(first).toMatch(/^[0-9a-f]{64}$/);
    expect(sourceFingerprint(root)).toBe(first);
  });

  it("is the same when Windows checked the files out with CRLF line endings", () => {
    const dir = copyOfSource();
    try {
      const before = sourceFingerprint(dir);
      for (const path of textFiles(join(dir, "src")).slice(0, 40)) {
        writeFileSync(path, readFileSync(path, "utf8").replace(/\n/g, "\r\n"));
      }
      expect(sourceFingerprint(dir)).toBe(before);
      expect(before).toBe(sourceFingerprint(root));
    } finally {
      rmSync(dir, { recursive: true, force: true });
    }
  });

  it("changes when one source file or the lockfile changes, or a file is added", () => {
    const dir = copyOfSource();
    try {
      const before = sourceFingerprint(dir);
      const file = join(dir, "src/extension/settings.ts");
      const original = readFileSync(file, "utf8");
      writeFileSync(file, `${original}// changed\n`);
      const changed = sourceFingerprint(dir);
      expect(changed).not.toBe(before);
      writeFileSync(file, original);
      expect(sourceFingerprint(dir)).toBe(before);
      writeFileSync(
        join(dir, "package-lock.json"),
        `${readFileSync(join(dir, "package-lock.json"), "utf8")} `,
      );
      expect(sourceFingerprint(dir)).not.toBe(before);
      writeFileSync(join(dir, "src/new-file.ts"), "export {};\n");
      expect(sourceFingerprint(dir)).not.toBe(changed);
    } finally {
      rmSync(dir, { recursive: true, force: true });
    }
  });

  it("is the sha256 of the sorted paths and the bytes, with each path and length in it", () => {
    const dir = copyOfSource();
    try {
      const all = (d: string, base = ""): string[] =>
        readdirSync(join(d, base), { withFileTypes: true }).flatMap((e) =>
          e.isDirectory() ? all(d, `${base}${e.name}/`) : [`${base}${e.name}`],
        );
      const paths = [...all(dir, "src/"), "package-lock.json"].sort();
      const hash = createHash("sha256");
      for (const path of paths) {
        let bytes = readFileSync(join(dir, path));
        if (/\.(?:ts|tsx|js|mjs|json|html|css|md|svg|webmanifest|txt)$/i.test(path)) {
          bytes = Buffer.from(bytes.toString("utf8").replace(/\r\n?/g, "\n"));
        }
        hash.update(`${path}\0${bytes.length}\0`);
        hash.update(bytes);
      }
      expect(sourceFingerprint(dir)).toBe(hash.digest("hex"));
    } finally {
      rmSync(dir, { recursive: true, force: true });
    }
  });

  it("changes when a file is only renamed or moved, and when bytes move between files", () => {
    const dir = copyOfSource();
    try {
      const before = sourceFingerprint(dir);
      renameSync(join(dir, "src/extension/settings.ts"), join(dir, "src/extension/settings2.ts"));
      const renamed = sourceFingerprint(dir);
      expect(renamed).not.toBe(before);
      mkdirSync(join(dir, "src/extra"));
      renameSync(join(dir, "src/extension/settings2.ts"), join(dir, "src/extra/settings2.ts"));
      expect(sourceFingerprint(dir)).not.toBe(renamed);
      // "ab" + "c" is not "a" + "bc"
      writeFileSync(join(dir, "src/x1.ts"), "ab");
      writeFileSync(join(dir, "src/x2.ts"), "c");
      const one = sourceFingerprint(dir);
      writeFileSync(join(dir, "src/x1.ts"), "a");
      writeFileSync(join(dir, "src/x2.ts"), "bc");
      expect(sourceFingerprint(dir)).not.toBe(one);
    } finally {
      rmSync(dir, { recursive: true, force: true });
    }
  });

  it("is what the extension build bakes in and what the dashboard build publishes", () => {
    const out = join(root, "dist", "fingerprint-test");
    try {
      execFileSync("node", ["scripts/build-extension.mjs", "--out", out], {
        cwd: root,
        stdio: "ignore",
      });
      expect(readFileSync(join(out, "background.js"), "utf8")).toContain(sourceFingerprint(root));
      // Pictures in ESPN's room alone (#2810): the Sleeper script holds no picture address.
      const script = (name: string): string => readFileSync(join(out, name), "utf8");
      expect(script("content.js")).not.toMatch(/espncdn|sleepercdn/);
      expect(script("espn.js")).toContain("https://a.espncdn.com");
      expect(script("espn.js")).not.toContain("sleepercdn");
      execFileSync("node", ["scripts/build-extension.mjs", "--store", "--out", out], {
        cwd: root,
        stdio: "ignore",
      });
      expect(readFileSync(join(out, "background.js"), "utf8")).not.toContain(
        sourceFingerprint(root),
      );
    } finally {
      rmSync(out, { recursive: true, force: true });
    }
    const emitted: { fileName: string; source: string }[] = [];
    buildIdPlugin(root).generateBundle.call({ emitFile: (file) => emitted.push(file) });
    expect(emitted).toHaveLength(1);
    expect(emitted[0]?.fileName).toBe("build-id.json");
    expect(JSON.parse(emitted[0]?.source ?? "")).toEqual({
      source: sourceFingerprint(root),
      extension: extensionFingerprint(root),
    });
    expect(statSync(join(root, "src")).isDirectory()).toBe(true);
  });
});

function setup(over: Partial<FreshnessDeps> & { start?: number } = {}) {
  const data: Record<string, unknown> = {};
  let now = over.start ?? 1_000 * HOUR;
  const remote = { value: B as string | null };
  const access = { value: 200 as number | typeof NO_KEY | null };
  const badges: string[] = [];
  const asked = { remote: 0, access: 0 };
  const deps: FreshnessDeps = {
    local: {
      get: (keys) =>
        Promise.resolve(Object.fromEntries(keys.filter((k) => k in data).map((k) => [k, data[k]]))),
      set: (items) => {
        Object.assign(data, JSON.parse(JSON.stringify(items)) as object);
        return Promise.resolve();
      },
    },
    now: () => now,
    builtSource: A,
    fetchRemote: () => {
      asked.remote++;
      return Promise.resolve(remote.value);
    },
    accessStatus: () => {
      asked.access++;
      return Promise.resolve(access.value);
    },
    setBadge: (text) => {
      badges.push(text);
      return Promise.resolve();
    },
    ...over,
  };
  return {
    f: new Freshness(deps),
    data,
    remote,
    access,
    badges,
    asked,
    advance: (ms: number) => (now += ms),
    now: () => now,
  };
}

describe("out of date", () => {
  it("says nothing at 23 hours of difference and speaks at 25", async () => {
    const t = setup();
    expect(await t.f.check()).toEqual([]);
    t.advance(23 * HOUR);
    expect(await t.f.check()).toEqual([]);
    t.advance(2 * HOUR);
    const lines = await t.f.check();
    expect(lines).toHaveLength(1);
    expect(lines[0]?.kind).toBe("out-of-date");
    expect(lines[0]?.text).toMatch(
      /^This copy is older than the newest one \(since \w{3}\)\. Your PC should have updated it: run the home setup command, then press Reload on chrome:\/\/extensions\.$/,
    );
    expect(t.badges.at(-1)).toBe("!");
    expect(OUT_OF_DATE_AFTER_MS).toBe(24 * HOUR);
  });

  it("a new merge inside the 24 hours doesn't restart the count", async () => {
    const t = setup();
    await t.f.check();
    t.advance(20 * HOUR);
    t.remote.value = C; // the server moved on again
    await t.f.check();
    t.advance(5 * HOUR);
    expect((await t.f.check()).map((l) => l.kind)).toEqual(["out-of-date"]);
  });

  it("an update of the extension in between does restart it", async () => {
    const t = setup();
    await t.f.check();
    t.advance(20 * HOUR);
    const updated = new Freshness({
      local: (t.f as unknown as { deps: FreshnessDeps }).deps.local,
      now: t.now,
      builtSource: C,
      fetchRemote: () => Promise.resolve(B),
      accessStatus: () => Promise.resolve(200),
      setBadge: () => Promise.resolve(),
    });
    await updated.check(); // still different from the server, but a new build: counting again
    t.advance(5 * HOUR);
    expect(await updated.check()).toEqual([]);
    t.advance(20 * HOUR);
    expect((await updated.check()).map((l) => l.kind)).toEqual(["out-of-date"]);
  });

  it("the mark goes away by itself once the copy matches the server", async () => {
    const t = setup();
    await t.f.check();
    t.advance(30 * HOUR);
    expect((await t.f.check()).length).toBe(1);
    t.remote.value = A;
    expect(await t.f.check()).toEqual([]);
    expect(t.badges.at(-1)).toBe("");
    expect(t.data[STALE_KEY]).toBeNull();
  });

  it("a server that can't be reached, or answers something else, changes nothing", async () => {
    const t = setup();
    await t.f.check();
    t.advance(30 * HOUR);
    t.remote.value = null; // offline, no such file, or an HTML page
    expect((await t.f.check()).map((l) => l.kind)).toEqual(["out-of-date"]);
    const fresh = setup();
    fresh.remote.value = null;
    fresh.advance(100 * HOUR);
    expect(await fresh.f.check()).toEqual([]);
  });

  it("a failing request is no news either", async () => {
    const t = setup({
      fetchRemote: () => Promise.reject(new Error("offline")),
      accessStatus: () => Promise.reject(new Error("offline")),
    });
    expect(await t.f.check()).toEqual([]);
  });

  it("a store build never makes the request and is never out of date", async () => {
    const t = setup({ builtSource: null });
    t.advance(100 * HOUR);
    expect(await t.f.check()).toEqual([]);
    t.advance(100 * HOUR);
    expect(await t.f.check()).toEqual([]);
    expect(t.asked.remote).toBe(0);
  });
});

describe("sign in again", () => {
  it("a refused key sets the mark and a good one clears it", async () => {
    const t = setup({ builtSource: null });
    t.access.value = 401;
    expect((await t.f.check()).map((l) => l.text)).toEqual(["Sign in again."]);
    expect(t.badges.at(-1)).toBe("!");
    t.access.value = 403;
    expect((await t.f.check()).length).toBe(1);
    t.access.value = 200;
    expect(await t.f.check()).toEqual([]);
    expect(t.badges.at(-1)).toBe("");
    expect(t.data[REFUSED_KEY]).toBe(false);
  });

  it("an unreachable server or a server error doesn't count as refused", async () => {
    const t = setup({ builtSource: null });
    t.access.value = 401;
    await t.f.check();
    t.access.value = null;
    expect((await t.f.check()).length).toBe(1); // unchanged: still what it last knew
    t.access.value = 200;
    await t.f.check();
    t.access.value = 500;
    expect(await t.f.check()).toEqual([]);
  });

  it("a 429, 500 or 503 after a refusal keeps the refusal; only a 2xx clears it", async () => {
    const t = setup({ builtSource: null });
    t.access.value = 401;
    await t.f.check();
    for (const status of [429, 500, 503, 404]) {
      t.access.value = status;
      expect((await t.f.check()).map((l) => l.kind)).toEqual(["sign-in"]);
    }
    t.access.value = 204;
    expect(await t.f.check()).toEqual([]);
  });

  it("without a saved key nothing was refused: the mark and line go away", async () => {
    const t = setup({ builtSource: null });
    t.access.value = 401;
    await t.f.check();
    t.access.value = NO_KEY;
    expect(await t.f.check()).toEqual([]);
    expect(t.data[REFUSED_KEY]).toBe(false);
    expect(t.badges.at(-1)).toBe("");
  });

  it("a new key takes the mark away at once, and a change during a look gets a second look", async () => {
    const t = setup({ builtSource: null });
    t.access.value = 401;
    await t.f.check();
    t.access.value = 200;
    expect(await t.f.settingsChanged()).toEqual([]);
    expect(t.badges.at(-1)).toBe("");
    // the look under way holds the old key's answer (401): a second look follows it
    const answers = [401, 200];
    let release: () => void = () => undefined;
    const gate = new Promise<void>((resolve) => (release = resolve));
    const slow = setup({
      builtSource: null,
      accessStatus: async () => {
        const status = answers.shift() ?? 200;
        if (status === 401) await gate;
        return status;
      },
    });
    const first = slow.f.check();
    const second = slow.f.settingsChanged();
    release();
    expect(await first).toEqual([]);
    expect(await second).toEqual([]);
    expect(answers).toEqual([]);
    expect(slow.data[REFUSED_KEY]).toBe(false);
  });

  it("overlapping checks share one look", async () => {
    const t = setup();
    await Promise.all([t.f.check(), t.f.check(), t.f.check()]);
    expect(t.asked).toEqual({ remote: 1, access: 1 });
  });

  it("a failing toolbar mark doesn't stop the line being kept", async () => {
    const t = setup({ builtSource: null, setBadge: () => Promise.reject(new Error("no action")) });
    t.access.value = 401;
    expect((await t.f.check()).length).toBe(1);
    expect(t.data[ATTENTION_KEY]).toHaveLength(1);
  });

  it("show() names the out-of-date copy only for the build the difference was seen on", async () => {
    const t = setup();
    await t.f.check();
    t.advance(30 * HOUR);
    expect(await t.f.show()).toHaveLength(1);
    t.data[STALE_KEY] = { since: 1, builtAs: C };
    expect(await t.f.show()).toEqual([]);
    t.data[STALE_KEY] = { since: t.now() - 2 * HOUR };
    expect(await t.f.show()).toEqual([]);
  });
});

describe("the worker's wiring", () => {
  it("creates the alarm only when it is missing", async () => {
    const create = vi.fn();
    expect(await ensureFreshnessAlarm({ get: () => Promise.resolve(undefined), create })).toBe(
      true,
    );
    expect(create).toHaveBeenCalledWith(FRESHNESS_ALARM, { periodInMinutes: FRESHNESS_MINUTES });
    const again = vi.fn();
    expect(await ensureFreshnessAlarm({ get: () => Promise.resolve({}), create: again })).toBe(
      false,
    );
    expect(again).not.toHaveBeenCalled();
  });

  it("the alarm asks for a look, other alarms don't", () => {
    const f = { check: vi.fn(() => Promise.resolve([])) };
    expect(onFreshnessAlarm("something-else", f)).toBe(false);
    expect(f.check).not.toHaveBeenCalled();
    expect(onFreshnessAlarm(FRESHNESS_ALARM, f)).toBe(true);
    expect(f.check).toHaveBeenCalledTimes(1);
  });

  it("a new key or server asks for a new look; leagues or the switch only re-read", () => {
    const f = () => ({
      show: vi.fn(() => Promise.resolve([])),
      settingsChanged: vi.fn(() => Promise.resolve([])),
    });
    for (const key of ["token", "serverUrl", "signedInAs"]) {
      const g = f();
      onFreshnessStorage({ [key]: {} }, "local", g);
      expect(g.settingsChanged).toHaveBeenCalledTimes(1);
      expect(g.show).not.toHaveBeenCalled();
    }
    for (const key of ["espnBackgroundLeagues", ENABLED_KEY]) {
      const g = f();
      onFreshnessStorage({ [key]: {} }, "local", g);
      expect(g.show).toHaveBeenCalledTimes(1);
      expect(g.settingsChanged).not.toHaveBeenCalled();
    }
    const other = f();
    onFreshnessStorage({ token: {} }, "session", other);
    onFreshnessStorage({ unrelated: {} }, "local", other);
    expect(other.show).not.toHaveBeenCalled();
    expect(other.settingsChanged).not.toHaveBeenCalled();
  });
});

describe("an ESPN league that needs a visit", () => {
  const league = (leagueId: string, problem: string | null) => ({
    leagueId,
    season: 2026,
    teamId: 3,
    lastSentAt: 1,
    lastHistoryAt: null,
    problem,
  });

  it("is named, until the league is visited", async () => {
    const t = setup({ builtSource: null });
    t.data.espnBackgroundLeagues = [
      league("12345", AUTH_PROBLEM),
      league("2", null),
      league("3", STOPPED_BY_PERSON),
      league("4", "Season over."),
      league("5", TEAM_PROBLEM),
      league("6", GONE_PROBLEM),
    ];
    const lines = await t.f.show();
    expect(lines.map((l) => l.text)).toEqual(["Open league 12345 on ESPN once."]);
    expect(t.data[ATTENTION_KEY]).toEqual(lines);
    t.data.espnBackgroundLeagues = [league("12345", null)];
    expect(await t.f.show()).toEqual([]);
    expect(t.badges.at(-1)).toBe("");
  });

  it("a league past its season, or any league while the reading is switched off, says nothing", async () => {
    const t = setup({ builtSource: null, start: Date.UTC(2027, 5, 1) });
    t.data.espnBackgroundLeagues = [
      { ...league("1", AUTH_PROBLEM), season: 2026 },
      { ...league("2", AUTH_PROBLEM), season: 2027 },
    ];
    expect((await t.f.show()).map((l) => l.text)).toEqual(["Open league 2 on ESPN once."]);
    t.data[ENABLED_KEY] = false;
    expect(await t.f.show()).toEqual([]);
    expect(t.badges.at(-1)).toBe("");
    t.data[ENABLED_KEY] = true;
    expect(await t.f.show()).toHaveLength(1);
  });

  it("no longer says to open a deleted league or one without your team", () => {
    expect(GONE_PROBLEM).not.toMatch(/Open the league/);
    expect(TEAM_PROBLEM).not.toMatch(/Open the league/);
  });

  it("needVisit ignores anything that isn't a stopped league", () => {
    expect(needVisit("nope", 0)).toEqual([]);
    expect(needVisit([null, 3, {}], 0)).toEqual([]);
  });
});

describe("what the worker asks the server", () => {
  const ok = { ok: true as const, url: "https://srv.test", token: "ots_x" };
  const reply = (status: number, body: unknown) => ({
    status,
    ok: status >= 200 && status < 300,
    json: () => (body instanceof Error ? Promise.reject(body) : Promise.resolve(body)),
  });

  it("reads the published fingerprint without a key, and nothing else", async () => {
    const fetchFn = vi.fn(() => Promise.resolve(reply(200, { source: A })));
    expect(await fetchBuildId(ok, fetchFn)).toBe(A);
    expect(fetchFn).toHaveBeenCalledWith(
      "https://srv.test/app/build-id.json",
      expect.not.objectContaining({ headers: expect.anything() }),
    );
  });

  it("says nothing for a missing file, an HTML page, junk, a failure or no server", async () => {
    expect(await fetchBuildId(ok, () => Promise.resolve(reply(404, {})))).toBeNull();
    expect(
      await fetchBuildId(ok, () => Promise.resolve(reply(200, new Error("<html>")))),
    ).toBeNull();
    expect(
      await fetchBuildId(ok, () => Promise.resolve(reply(200, { source: "short" }))),
    ).toBeNull();
    expect(await fetchBuildId(ok, () => Promise.reject(new Error("offline")))).toBeNull();
    expect(await fetchBuildId({ ok: false, problem: "x" }, vi.fn())).toBeNull();
    expect(remoteSource(null)).toBeNull();
    expect(remoteSource({ source: 5 })).toBeNull();
  });

  it("asks the key check with the key, and reports its status", async () => {
    const fetchFn = vi.fn((_url: string, _init: { headers?: Record<string, string> }) =>
      Promise.resolve(reply(401, {})),
    );
    expect(await fetchAccessStatus(ok, fetchFn)).toBe(401);
    expect(fetchFn.mock.calls[0]?.[0]).toBe("https://srv.test/api/v1/access");
    expect(fetchFn.mock.calls[0]?.[1].headers).toEqual({ Authorization: "Bearer ots_x" });
    expect(await fetchAccessStatus(ok, () => Promise.reject(new Error("offline")))).toBeNull();
    expect(await fetchAccessStatus({ ok: false, problem: "x" }, vi.fn())).toBeNull();
  });

  it("doesn't ask the key check without a key", async () => {
    const fetchFn = vi.fn();
    expect(await fetchAccessStatus({ ...ok, token: "" }, fetchFn)).toBe(NO_KEY);
    expect(fetchFn).not.toHaveBeenCalled();
  });

  it("knows that nobody is signed in on Handcuff's own server, so nothing was refused", async () => {
    const signedOut = serverFor({ serverUrl: DEFAULT_SERVER_URL, token: "" });
    const server = signedOut.ok ? { ...signedOut, token: "" } : signedOut;
    expect(await fetchAccessStatus(server, vi.fn())).toBe(NO_KEY);
  });

  it("ignores a fingerprint in a failed answer", async () => {
    expect(await fetchBuildId(ok, () => Promise.resolve(reply(404, { source: A })))).toBeNull();
  });

  it("gives up on a request that never answers", async () => {
    vi.useFakeTimers();
    try {
      const hang = (_url: string, init: { signal: AbortSignal }) =>
        new Promise<never>((_resolve, reject) => {
          init.signal.addEventListener("abort", () => reject(new Error("aborted")));
        });
      const pending = fetchBuildId(ok, hang);
      const status = fetchAccessStatus(ok, hang);
      await vi.advanceTimersByTimeAsync(10_001);
      expect(await pending).toBeNull();
      expect(await status).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });
});
