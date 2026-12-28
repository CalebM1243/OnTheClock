/** The service worker (public/sw.js), run against a stand-in for its global scope. */
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it, vi } from "vitest";

import { APP_ICON_SIZES, appIconPng } from "../scripts/icons.mjs";

const PUBLIC = join(import.meta.dirname, "../src/dashboard/public");
const SCOPE = "https://s/app/";

type Handler = (event: any) => void;

function worker(windows: any[] = []) {
  const handlers = new Map<string, Handler>();
  const shown = vi.fn(() => Promise.resolve());
  const openWindow = vi.fn(() => Promise.resolve());
  const self = {
    registration: { scope: SCOPE, showNotification: shown },
    clients: {
      claim: () => Promise.resolve(),
      matchAll: () => Promise.resolve(windows),
      openWindow,
    },
    skipWaiting: vi.fn(),
    addEventListener: (type: string, f: Handler) => void handlers.set(type, f),
  };
  // What tests/offline.test.ts looks at closely; here it only has to be there.
  const caches = {
    open: () => Promise.reject(new Error("no storage here")),
    keys: () => Promise.resolve([]),
  };
  // The worker is a plain script, not a module: run it with this `self`.
  // eslint-disable-next-line @typescript-eslint/no-implied-eval
  new Function("self", "caches", readFileSync(join(PUBLIC, "sw.js"), "utf8"))(self, caches);
  const fire = async (type: string, event: object = {}): Promise<void> => {
    let work: Promise<unknown> = Promise.resolve();
    handlers.get(type)?.({ ...event, waitUntil: (p: Promise<unknown>) => (work = p) });
    await work;
  };
  return { self, handlers, shown, openWindow, fire };
}

const data = (value: unknown) => ({ data: { json: () => value } });
const tap = (url: unknown) => ({ notification: { close: vi.fn(), data: { url } } });

describe("the service worker", () => {
  it("shows what was pushed, with a link inside the app", async () => {
    const w = worker();
    await w.fire("install");
    await w.fire("activate");
    await w.fire("push", data({ title: "T", body: "B", url: "/app/league/#lineup", tag: "x" }));
    expect(w.shown).toHaveBeenCalledWith("T", {
      body: "B",
      tag: "x",
      icon: `${SCOPE}icons/icon-192.png`,
      badge: `${SCOPE}icons/badge-96.png`,
      data: { url: `${SCOPE}league/#lineup` },
    });
    expect(w.self.skipWaiting).toHaveBeenCalled();
  });

  it("shows each push under its own tag, so two alerts both stay on the phone", async () => {
    const w = worker();
    for (const tag of ["kickoff-1-100", "kickoff-1-200"]) {
      await w.fire("push", data({ title: "T", body: tag, url: "/app/league/#lineup", tag }));
    }
    const shown = w.shown.mock.calls as unknown as [string, { tag: string; body: string }][];
    expect(shown.map((call) => call[1].tag)).toEqual(["kickoff-1-100", "kickoff-1-200"]);
    expect(new Set(shown.map((call) => call[1].tag)).size).toBe(2);
  });

  it("always shows something, and never links to another site", async () => {
    const w = worker();
    const broken = {
      data: {
        json: () => {
          throw new Error("not json");
        },
      },
    };
    for (const event of [broken, {}, data(null), data({ url: "https://example.com/" })]) {
      await w.fire("push", event);
    }
    await w.fire("push", data({ url: "http://[" }));
    expect(w.shown).toHaveBeenCalledTimes(5);
    for (const call of w.shown.mock.calls as unknown as [string, { data: { url: string } }][]) {
      expect(call[0]).toBe("Handcuff");
      expect(call[1].data.url).toBe(`${SCOPE}league/`);
    }
  });

  it("opens the usage page in a window of its own, and no other address outside", async () => {
    const league = { url: `${SCOPE}league/`, postMessage: vi.fn(), focus: vi.fn() };
    const w = worker([league]);
    await w.fire("push", data({ title: "T", url: "/admin/usage", tag: "signups" }));
    const shown = w.shown.mock.calls as unknown as [string, { data: { url: string } }][];
    expect(shown[0]![1].data.url).toBe("https://s/admin/usage");
    await w.fire("notificationclick", tap("https://s/admin/usage"));
    expect(w.openWindow).toHaveBeenCalledWith("https://s/admin/usage");
    expect(league.postMessage).not.toHaveBeenCalled();
    for (const url of [
      "/admin",
      "/admin/usage/../x",
      "//other.site/admin/usage",
      "https://other.site/admin/usage",
      "/admin/usage?x=1",
    ]) {
      await w.fire("push", data({ title: "T", url }));
    }
    for (const call of shown.slice(1)) expect(call[1].data.url).toBe(`${SCOPE}league/`);
  });

  it("opens the league page on a tap, or tells the one already open", async () => {
    const closed = worker();
    const event = tap(`${SCOPE}league/#lineup`);
    await closed.fire("notificationclick", event);
    expect(event.notification.close).toHaveBeenCalled();
    expect(closed.openWindow).toHaveBeenCalledWith(`${SCOPE}league/#lineup`);

    const page = {
      url: `${SCOPE}league/`,
      postMessage: vi.fn(),
      focus: vi.fn(() => Promise.reject(new Error("no gesture"))),
    };
    const open = worker([{ url: `${SCOPE}stats/` }, page]);
    await open.fire("notificationclick", tap(`${SCOPE}league/#lineup`));
    expect(page.postMessage).toHaveBeenCalledWith({
      type: "ontheclock-open",
      url: `${SCOPE}league/#lineup`,
    });
    expect(open.openWindow).not.toHaveBeenCalled();
  });

  it("opens a window of its own for a link the League page can't show", async () => {
    const shown = { url: `${SCOPE}league/`, postMessage: vi.fn(), focus: vi.fn() };
    const open = worker([shown]);
    await open.fire("notificationclick", tap(`${SCOPE}?draft=91`));
    expect(open.openWindow).toHaveBeenCalledWith(`${SCOPE}?draft=91`);
    // Asked what it is, but not told to open anything.
    const told = shown.postMessage.mock.calls.map(([message]) => message.type);
    expect(told).not.toContain("ontheclock-open");
  });
});

describe("the home-screen app", () => {
  it("opens on the league page as its own app, with icons that are what the code draws", () => {
    const manifest = JSON.parse(readFileSync(join(PUBLIC, "manifest.webmanifest"), "utf8"));
    expect(manifest.display).toBe("standalone");
    expect(manifest.start_url).toBe("./league/");
    expect(manifest.scope).toBe("./");
    for (const size of APP_ICON_SIZES) {
      expect(readFileSync(join(PUBLIC, "icons", `icon-${size}.png`))).toEqual(appIconPng(size));
    }
    // Drawing the icons is several seconds of arithmetic, over 10 on a busy CI runner.
  }, 40_000);
});
