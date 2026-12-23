/** The never-blank first screen: the build step that puts it on every page, and the script
 * that reloads a page whose script was lost (public/boot-guard.js), run against stand-ins. */
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

import { afterEach, describe, expect, it, vi } from "vitest";

import { BOOT_APP, withBootGuard } from "../scripts/boot-guard-plugin.mjs";

const DASHBOARD = join(import.meta.dirname, "../src/dashboard");
const GUARD = readFileSync(join(DASHBOARD, "public/boot-guard.js"), "utf8");

/** Every page's source and where it is built, like `/league/index.html`. */
function pages(): { path: string; html: string }[] {
  const found = [
    { path: "/index.html", html: readFileSync(join(DASHBOARD, "index.html"), "utf8") },
  ];
  for (const entry of readdirSync(DASHBOARD, { withFileTypes: true })) {
    if (!entry.isDirectory()) continue;
    try {
      const file = join(DASHBOARD, entry.name, "index.html");
      found.push({ path: `/${entry.name}/index.html`, html: readFileSync(file, "utf8") });
    } catch {
      // A folder of code, not a page.
    }
  }
  return found;
}

describe("the first screen of every page", () => {
  const all = pages();
  // Static text with no script cannot be left blank by a lost script.
  const STATIC = ["/guide/index.html", "/privacy/index.html", "/terms/index.html"];

  it("lists the pages it checks", () => {
    expect(all.map((p) => p.path).sort()).toEqual(
      [
        "/index.html",
        "/account/index.html",
        "/board/index.html",
        "/cheatsheet/index.html",
        "/dynasty/index.html",
        "/keepers/index.html",
        "/league/index.html",
        "/practice/index.html",
        "/rewind/index.html",
        "/scouting/index.html",
        "/stats/index.html",
        "/strategies/index.html",
        ...STATIC,
      ].sort(),
    );
  });

  it("gets the text, the style and the guard script first, on every page with an app", () => {
    for (const { path, html } of all) {
      const built = withBootGuard(html, path);
      if (STATIC.includes(path)) {
        expect(built, path).toBe(html);
        expect(html, path).not.toContain("<script");
        continue;
      }
      const up = path === "/index.html" ? "./" : "../";
      expect(built, path).toContain(BOOT_APP);
      expect(built, path).toContain("Opening OnTheClock…");
      expect(built, path).toContain("This is taking long. Your signal may be weak.");
      expect(built, path).toContain(`<script async src="${up}boot-guard.js"></script>`);
      // Before the app's own script, and no inline script or handler (the policy has none).
      expect(built.indexOf("boot-guard.js"), path).toBeLessThan(built.indexOf('type="module"'));
      expect(built.replace(/<script async src="[^"]+"><\/script>/g, ""), path).not.toMatch(
        /<script(?![^>]*\bsrc=)|\son\w+=/,
      );
    }
  });

  it("changes nothing else, and does it once", () => {
    const html = readFileSync(join(DASHBOARD, "league/index.html"), "utf8");
    const built = withBootGuard(html, "/league/index.html");
    expect(withBootGuard(built, "/league/index.html")).toBe(built);
    expect(built.replace(BOOT_APP, '<main id="app"></main>')).toContain('<main id="app"></main>');
    expect(built).toContain('<script type="module" src="../../league/main.tsx"></script>');
  });
});

describe("the guard script", () => {
  afterEach(() => vi.useRealTimers());

  function page(
    over: {
      waiting?: boolean;
      kept?: string | null;
      broken?: boolean;
      offline?: boolean;
      ready?: string;
    } = {},
  ) {
    const listeners = new Map<string, Array<(event: any) => void>>();
    const on = (type: string, f: (event: any) => void) =>
      void listeners.set(type, [...(listeners.get(type) ?? []), f]);
    const storage = new Map<string, string>();
    if (over.kept !== undefined && over.kept !== null) storage.set("otc-boot-reloads", over.kept);
    const state = { offline: over.offline === true, started: false };
    const reload = vi.fn();
    const win = {
      addEventListener: on,
      sessionStorage: {
        getItem: (k: string) => storage.get(k) ?? null,
        setItem: (k: string, v: string) => {
          if (over.broken === true) throw new Error("private mode");
          storage.set(k, v);
        },
      },
      location: { reload },
    };
    const nav = {
      get onLine() {
        return !state.offline;
      },
    };
    const doc = {
      readyState: over.ready ?? "loading",
      addEventListener: on,
      querySelector: () => (over.waiting === false || state.started ? null : {}),
    };
    // eslint-disable-next-line @typescript-eslint/no-implied-eval
    new Function(
      "window",
      "document",
      "sessionStorage",
      "location",
      "navigator",
      "setTimeout",
      "Date",
      GUARD,
    )(win, doc, win.sessionStorage, win.location, nav, setTimeout, Date);
    const fire = (type: string, event: object) =>
      (listeners.get(type) ?? []).forEach((f) => f(event));
    return { fire, reload, storage, win, state };
  }

  const script = { target: { tagName: "SCRIPT" } };

  it("reloads after 3 seconds when a script was refused, once", () => {
    vi.useFakeTimers();
    const { fire, reload } = page();
    fire("error", script);
    fire("error", script);
    vi.advanceTimersByTime(2999);
    expect(reload).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1);
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("reloads at once when the phone comes back online, and only once", () => {
    vi.useFakeTimers();
    const { fire, reload } = page();
    fire("error", { target: { tagName: "LINK", rel: "modulepreload" } });
    fire("online", {});
    expect(reload).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(5000);
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("treats a script that arrived cut off (an error on the window) the same", () => {
    vi.useFakeTimers();
    const { fire, reload } = page();
    fire("error", { target: null, message: "SyntaxError" });
    vi.advanceTimersByTime(3000);
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("ignores other failures, and everything once the app has started", () => {
    vi.useFakeTimers();
    const first = page();
    first.fire("error", { target: { tagName: "IMG" } });
    first.fire("error", { target: { tagName: "LINK", rel: "stylesheet" } });
    vi.advanceTimersByTime(10_000);
    expect(first.reload).not.toHaveBeenCalled();
    const started = page({ waiting: false });
    started.fire("error", script);
    started.fire("error", { target: null });
    vi.advanceTimersByTime(10_000);
    expect(started.reload).not.toHaveBeenCalled();
  });

  it("makes at most two reloads in a minute, then leaves the text and button", () => {
    vi.useFakeTimers();
    vi.setSystemTime(1_000_000);
    const now = Date.now();
    const { fire, reload } = page({ kept: JSON.stringify([now - 30_000, now - 5_000]) });
    fire("error", script);
    vi.advanceTimersByTime(60_000);
    expect(reload).not.toHaveBeenCalled();
    // An old one has expired: one more is allowed.
    vi.setSystemTime(now);
    const again = page({ kept: JSON.stringify([now - 90_000, now - 5_000]) });
    again.fire("error", script);
    vi.advanceTimersByTime(3000);
    expect(again.reload).toHaveBeenCalledTimes(1);
    expect(JSON.parse(again.storage.get("otc-boot-reloads") ?? "[]")).toHaveLength(2);
  });

  it("never reloads when it can't count (storage refuses), so it can't loop", () => {
    vi.useFakeTimers();
    const { fire, reload } = page({ broken: true });
    fire("error", script);
    vi.advanceTimersByTime(60_000);
    expect(reload).not.toHaveBeenCalled();
  });

  it("waits for the signal when offline instead of showing the browser's error page", () => {
    vi.useFakeTimers();
    const { fire, reload, storage, state } = page({ offline: true });
    fire("error", script);
    vi.advanceTimersByTime(60_000);
    expect(reload).not.toHaveBeenCalled();
    // Nothing was counted: the reload hadn't happened.
    expect(storage.get("otc-boot-reloads")).toBeUndefined();
    state.offline = false;
    fire("online", {});
    expect(reload).toHaveBeenCalledTimes(1);
    expect(JSON.parse(storage.get("otc-boot-reloads") ?? "[]")).toHaveLength(1);
  });

  it("checks for the signal when the 3 seconds are over, not when the script failed", () => {
    vi.useFakeTimers();
    const { fire, reload, state } = page({ offline: true });
    fire("error", script);
    state.offline = false;
    vi.advanceTimersByTime(3000);
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("arriving late (async): the words still on screen once the page has loaded mean a lost script", () => {
    vi.useFakeTimers();
    const late = page({ ready: "complete" });
    vi.advanceTimersByTime(3000);
    expect(late.reload).toHaveBeenCalledTimes(1);
    const loading = page();
    loading.fire("load", {});
    vi.advanceTimersByTime(3000);
    expect(loading.reload).toHaveBeenCalledTimes(1);
    const fine = page({ ready: "complete", waiting: false });
    fine.fire("load", {});
    vi.advanceTimersByTime(10_000);
    expect(fine.reload).not.toHaveBeenCalled();
  });

  it("doesn't reload an app that started while it waited", () => {
    vi.useFakeTimers();
    const { fire, reload, state } = page();
    fire("error", script);
    state.started = true;
    vi.advanceTimersByTime(3000);
    fire("online", {});
    expect(reload).not.toHaveBeenCalled();
  });

  it("treats a script that arrived cut off (an error on the window itself) as lost", () => {
    vi.useFakeTimers();
    const { fire, reload, win } = page();
    fire("error", { target: win });
    vi.advanceTimersByTime(3000);
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("reloads from the Reload link, keeping the address", () => {
    const { fire, reload } = page();
    const preventDefault = vi.fn();
    fire("click", { target: { closest: () => ({}) }, preventDefault });
    expect(preventDefault).toHaveBeenCalled();
    expect(reload).toHaveBeenCalledTimes(1);
    fire("click", { target: { closest: () => null }, preventDefault });
    expect(reload).toHaveBeenCalledTimes(1);
  });
});
