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

  it("finds every page, including ones added later", () => {
    expect(all.length).toBeGreaterThanOrEqual(15);
    expect(all.map((p) => p.path)).toContain("/league/index.html");
    expect(all.map((p) => p.path)).toContain("/practice/index.html");
  });

  it("gets the text, the style and the guard script first, on every page with an app", () => {
    for (const { path, html } of all) {
      const built = withBootGuard(html, path);
      // A page with an app must have the guard; only the plain pages, which read without
      // their script, may go without.
      if (!html.includes('<main id="app"')) {
        expect(STATIC, path).toContain(path);
        expect(built, path).toBe(html);
        continue;
      }
      const up = path === "/index.html" ? "./" : "../";
      expect(built, path).toContain(BOOT_APP);
      expect(built, path).toContain("Opening Handcuff…");
      expect(built, path).toContain("This is taking long. Your signal may be weak.");
      expect(built, path).toContain(`<script async src="${up}boot-guard.js"></script>`);
      // Before the app's own script, and no inline script or handler (the policy has none).
      expect(built.indexOf("boot-guard.js"), path).toBeLessThan(built.indexOf('type="module"'));
      expect(built.replace(/<script async src="[^"]+"><\/script>/g, ""), path).not.toMatch(
        /<script(?![^>]*\bsrc=)|\son\w+=/,
      );
    }
  });

  it("paints the page behind the words in the app's colors, in the device's or the saved mode", () => {
    const built = withBootGuard(
      readFileSync(join(DASHBOARD, "league/index.html"), "utf8"),
      "/league/index.html",
    );
    expect(built).toContain('<meta name="color-scheme" content="light dark">');
    for (const rule of [
      ":where(html,body){margin:0;background:#1a1210}",
      "@media(prefers-color-scheme:light){:where(:root:not([data-theme=dark])),:where(:root:not([data-theme=dark]) body){background:#f5efe3}}",
      ":where(:root[data-theme=light]),:where(:root[data-theme=light] body){background:#f5efe3}",
    ]) {
      expect(built).toContain(rule);
    }
  });

  it("leaves a running app alone: the text stays only while it is all #app holds", () => {
    const built = withBootGuard(
      readFileSync(join(DASHBOARD, "league/index.html"), "utf8"),
      "/league/index.html",
    );
    expect(built).toContain(".otc-boot:not(:only-child){display:none}");
    expect(GUARD).toContain("#app > [data-boot]:only-child");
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
      pending?: boolean;
      /** What `fetch` answers for each script; absent: the browser has no `fetch`. */
      fetch?: (url: string, init: { cache: string }) => Promise<unknown>;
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
      querySelector: (selector: string) => {
        if (selector.includes("data-pending")) return over.pending === true ? {} : null;
        return over.waiting === false || state.started ? null : {};
      },
      querySelectorAll: () => [
        { src: "https://s/app/assets/league-a.js" },
        { href: "https://s/app/assets/load-b.js" },
      ],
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
      "fetch",
      GUARD,
    )(win, doc, win.sessionStorage, win.location, nav, setTimeout, Date, over.fetch);
    const fire = (type: string, event: object) =>
      (listeners.get(type) ?? []).forEach((f) => f(event));
    return { fire, reload, storage, win, state };
  }

  const script = { target: { tagName: "SCRIPT" } };

  it("marks what is pressed in the first drawing, and nothing else", () => {
    const { fire } = page();
    const part = (tagName: string) => {
      const setAttribute = vi.fn();
      const found = { tagName, setAttribute };
      return {
        setAttribute,
        closest: (s: string) => (s.startsWith("[data-boot] :is") ? found : null),
      };
    };
    const button = part("BUTTON");
    fire("click", { type: "click", target: button });
    expect(button.setAttribute).toHaveBeenCalledWith("data-pressed", "");
    const field = part("INPUT");
    fire("click", { type: "click", target: field });
    fire("keydown", { type: "keydown", key: "a", target: field });
    expect(field.setAttribute).not.toHaveBeenCalled();
    fire("keydown", { type: "keydown", key: "Enter", target: field });
    expect(field.setAttribute).toHaveBeenCalledWith("data-pressed", "");
    fire("keydown", { type: "keydown", key: "Enter", target: { closest: () => null } });
  });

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

  it("waits for a piece the entry script is still fetching, and reloads when told it failed", () => {
    vi.useFakeTimers();
    // Loaded, text still there, but a piece is on its way: a slow download, not a lost script.
    const slow = page({ ready: "complete", pending: true });
    vi.advanceTimersByTime(30_000);
    expect(slow.reload).not.toHaveBeenCalled();
    // Still nothing after a minute: taken as lost after all.
    vi.advanceTimersByTime(31_000 + 3000);
    expect(slow.reload).toHaveBeenCalledTimes(1);
    // The fetch failed: said at once, so the usual three seconds apply.
    const failed = page({ ready: "complete", pending: true });
    failed.fire("otc-boot-lost", {});
    vi.advanceTimersByTime(3000);
    expect(failed.reload).toHaveBeenCalledTimes(1);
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

  const answer = () => Promise.resolve({ arrayBuffer: () => Promise.resolve(new ArrayBuffer(1)) });

  it("asks the network for every script again before it reloads by itself", async () => {
    vi.useFakeTimers();
    const fetch = vi.fn(answer);
    const { fire, reload } = page({ fetch });
    fire("error", script);
    vi.advanceTimersByTime(3000);
    expect(reload).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(0);
    expect(fetch.mock.calls).toEqual([
      ["https://s/app/assets/league-a.js", { cache: "reload" }],
      ["https://s/app/assets/load-b.js", { cache: "reload" }],
    ]);
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("does the same from the Reload link, and says at once that it heard", async () => {
    vi.useFakeTimers();
    const fetch = vi.fn(answer);
    const { fire, reload } = page({ fetch });
    const link = { textContent: "Reload" };
    fire("click", { target: { closest: () => link }, preventDefault: vi.fn() });
    expect(link.textContent).toBe("Reloading…");
    await vi.advanceTimersByTimeAsync(0);
    expect(fetch).toHaveBeenCalledTimes(2);
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("reloads plainly on a second tap, and only then", async () => {
    vi.useFakeTimers();
    const { fire, reload } = page({ fetch: () => new Promise(() => undefined) });
    const press = () => fire("click", { target: { closest: () => ({}) }, preventDefault: vi.fn() });
    press();
    expect(reload).not.toHaveBeenCalled();
    press();
    expect(reload).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(60_000);
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("reloads anyway after 8 seconds when a script never arrives", async () => {
    vi.useFakeTimers();
    const { fire, reload } = page({ fetch: () => new Promise(() => undefined) });
    fire("error", script);
    await vi.advanceTimersByTimeAsync(3000 + 7999);
    expect(reload).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1);
    expect(reload).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(60_000);
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("reloads anyway when asking fails", async () => {
    vi.useFakeTimers();
    const { fire, reload } = page({ fetch: () => Promise.reject(new Error("offline")) });
    fire("error", script);
    await vi.advanceTimersByTimeAsync(3000);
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

describe("the guard on a real page", () => {
  afterEach(() => {
    vi.useRealTimers();
    document.body.replaceChildren();
  });

  async function run(appStarted: boolean) {
    const app = document.createElement("main");
    app.id = "app";
    const boot = document.createElement("div");
    boot.setAttribute("data-boot", "");
    app.append(boot);
    if (appStarted) app.append(document.createElement("div"));
    document.body.replaceChildren(app);
    const listeners = new Map<string, (event: object) => void>();
    const reload = vi.fn();
    const storage = new Map<string, string>();
    const win = {
      addEventListener: (type: string, f: (event: object) => void) => void listeners.set(type, f),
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
      "fetch",
      GUARD,
    )(
      win,
      document,
      {
        getItem: (k: string) => storage.get(k) ?? null,
        setItem: (k: string, v: string) => void storage.set(k, v),
      },
      { reload },
      { onLine: true },
      setTimeout,
      Date,
      undefined,
    );
    listeners.get("error")?.({ target: { tagName: "SCRIPT" } });
    await vi.advanceTimersByTimeAsync(3000);
    return reload;
  }

  it("reloads while the text is all the app's place holds", async () => {
    vi.useFakeTimers();
    expect(await run(false)).toHaveBeenCalled();
  });

  it("never reloads an app that started and left the text beside its own screen", async () => {
    vi.useFakeTimers();
    const reload = await run(true);
    expect(reload).not.toHaveBeenCalled();
  });
});
