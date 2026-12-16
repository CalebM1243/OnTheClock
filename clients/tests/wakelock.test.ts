import { describe, expect, it, vi } from "vitest";

import { keepScreenOn } from "../src/dashboard/wakelock";

function fakes(visible = true) {
  const listeners = new Set<() => void>();
  const doc = {
    visibilityState: visible ? "visible" : "hidden",
    addEventListener: (_t: string, l: () => void) => void listeners.add(l),
    removeEventListener: (_t: string, l: () => void) => void listeners.delete(l),
  } as unknown as Document;
  const sentinels: { release: ReturnType<typeof vi.fn>; fire: () => void }[] = [];
  const request = vi.fn(() => {
    let onRelease: () => void = () => undefined;
    const sentinel = {
      release: vi.fn(() => Promise.resolve()),
      addEventListener: (_t: "release", l: () => void) => {
        onRelease = l;
      },
    };
    sentinels.push({ release: sentinel.release, fire: () => onRelease() });
    return Promise.resolve(sentinel);
  });
  const show = (state: "visible" | "hidden") => {
    (doc as { visibilityState: string }).visibilityState = state;
    listeners.forEach((l) => l());
  };
  return { doc, nav: { wakeLock: { request } }, request, sentinels, listeners, show };
}
const settle = () => new Promise((r) => setTimeout(r, 0));

describe("keepScreenOn", () => {
  it("does nothing where the browser has no Wake Lock", () => {
    const { doc } = fakes();
    expect(() => keepScreenOn({}, doc)()).not.toThrow();
  });

  it("asks once, and again after the page was hidden and shown", async () => {
    const f = fakes();
    keepScreenOn(f.nav, f.doc);
    await settle();
    expect(f.request).toHaveBeenCalledTimes(1);
    f.show("visible"); // still held: no second request
    await settle();
    expect(f.request).toHaveBeenCalledTimes(1);
    f.show("hidden");
    f.sentinels[0]!.fire(); // the browser released it
    f.show("visible");
    await settle();
    expect(f.request).toHaveBeenCalledTimes(2);
  });

  it("does not ask while the page is hidden", async () => {
    const f = fakes(false);
    keepScreenOn(f.nav, f.doc);
    await settle();
    expect(f.request).not.toHaveBeenCalled();
  });

  it("releases the lock and stops listening when stopped", async () => {
    const f = fakes();
    const stop = keepScreenOn(f.nav, f.doc);
    await settle();
    stop();
    expect(f.sentinels[0]!.release).toHaveBeenCalled();
    expect(f.listeners.size).toBe(0);
  });

  it("releases a lock that arrives after it was stopped", async () => {
    const f = fakes();
    const stop = keepScreenOn(f.nav, f.doc);
    stop();
    await settle();
    expect(f.sentinels[0]!.release).toHaveBeenCalled();
  });

  it("carries on when the browser refuses", async () => {
    const f = fakes();
    f.request.mockImplementationOnce(() => Promise.reject(new Error("battery")));
    keepScreenOn(f.nav, f.doc);
    await settle();
    f.show("visible");
    await settle();
    expect(f.request).toHaveBeenCalledTimes(2);
  });

  it("asks only once while a request is still pending", async () => {
    const f = fakes();
    keepScreenOn(f.nav, f.doc);
    f.show("visible");
    f.show("visible");
    await settle();
    expect(f.request).toHaveBeenCalledTimes(1);
  });

  it("ignores a late release of an older lock", async () => {
    const f = fakes();
    keepScreenOn(f.nav, f.doc);
    await settle();
    f.show("hidden");
    f.sentinels[0]!.fire(); // the browser releases lock A
    f.show("visible");
    await settle();
    expect(f.request).toHaveBeenCalledTimes(2); // lock B held
    f.sentinels[0]!.fire(); // A's release arrives again, late
    f.show("visible");
    await settle();
    expect(f.request).toHaveBeenCalledTimes(2); // B still counts as held
  });

  it("carries on when the browser throws at once, and asks again later", async () => {
    const f = fakes();
    f.request.mockImplementationOnce(() => {
      throw new Error("policy");
    });
    expect(() => keepScreenOn(f.nav, f.doc)).not.toThrow();
    f.show("visible");
    await settle();
    expect(f.request).toHaveBeenCalledTimes(2);
  });
});
