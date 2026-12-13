import { describe, expect, it, vi } from "vitest";

import { DevReloader, type DevReloadDeps } from "../src/extension/dev-reload";

function reloader(over: Partial<DevReloadDeps> = {}) {
  const reload = vi.fn();
  const log = vi.fn();
  let kept: string | null = null;
  const deps: DevReloadDeps = {
    builtAs: "mxl1z3a0-26e89be2",
    readBuildFile: () => Promise.resolve("mxl1z3a0-26e89be2\n"),
    busy: () => false,
    lastReloadFor: () => Promise.resolve(kept),
    rememberReloadFor: (id) => {
      kept = id;
      return Promise.resolve();
    },
    reload,
    log,
    ...over,
  };
  return { it: new DevReloader(deps), reload, log };
}

describe("DevReloader", () => {
  it("is off in a store build and never reads the folder", async () => {
    const read = vi.fn(() => Promise.resolve("newer-build-0001"));
    const { it: dev, reload } = reloader({ builtAs: null, readBuildFile: read });
    expect(dev.enabled).toBe(false);
    expect(await dev.check()).toBe("off");
    expect(read).not.toHaveBeenCalled();
    expect(reload).not.toHaveBeenCalled();
  });

  it("does nothing while the folder holds the build it is running", async () => {
    const { it: dev, reload } = reloader();
    expect(dev.enabled).toBe(true);
    expect(await dev.check()).toBe("same");
    expect(reload).not.toHaveBeenCalled();
  });

  it("reloads once the folder holds a newer build and no draft page is open", async () => {
    const {
      it: dev,
      reload,
      log,
    } = reloader({
      readBuildFile: () => Promise.resolve("mxl2aaaa-00000000\n"),
    });
    expect(await dev.check()).toBe("reloading");
    expect(reload).toHaveBeenCalledTimes(1);
    expect(log.mock.calls[0]![0]).toMatch(/newer build/);
    // Only ever once, however often it is asked.
    expect(await dev.check()).toBe("reloading");
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("waits while a draft page is open, and goes once it is closed", async () => {
    let open = true;
    const { it: dev, reload } = reloader({
      readBuildFile: () => Promise.resolve("mxl2aaaa-00000000"),
      busy: () => open,
    });
    expect(await dev.check()).toBe("waiting");
    expect(await dev.check()).toBe("waiting");
    expect(reload).not.toHaveBeenCalled();
    open = false;
    expect(await dev.check()).toBe("reloading");
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("treats a missing, unreadable or half-written file as no news", async () => {
    for (const read of [
      () => Promise.resolve(null),
      () => Promise.reject(new Error("Failed to fetch")),
      () => Promise.resolve(""),
      () => Promise.resolve("<html>not an id</html>"),
      () => Promise.resolve("x".repeat(65)),
    ]) {
      const { it: dev, reload } = reloader({ readBuildFile: read });
      expect(await dev.check()).toBe("same");
      expect(reload).not.toHaveBeenCalled();
    }
  });

  it("shares one look between checks that overlap", async () => {
    let answer: (text: string) => void = () => undefined;
    const read = vi.fn(
      () =>
        new Promise<string>((resolve) => {
          answer = resolve;
        }),
    );
    const { it: dev, reload } = reloader({ readBuildFile: read });
    const first = dev.check();
    const second = dev.check();
    answer("mxl2aaaa-00000000");
    expect(await first).toBe("reloading");
    expect(await second).toBe("reloading");
    expect(read).toHaveBeenCalledTimes(1);
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("reloads at most once for a build: a worker that comes back still old stays", async () => {
    // The same storage on both sides of the reload, as chrome.storage.local is.
    let kept: string | null = null;
    const store = {
      lastReloadFor: () => Promise.resolve(kept),
      rememberReloadFor: (id: string) => {
        kept = id;
        return Promise.resolve();
      },
    };
    const newer = () => Promise.resolve("mxl2aaaa-00000000");
    const before = reloader({ ...store, readBuildFile: newer });
    expect(await before.it.check()).toBe("reloading");
    expect(kept).toBe("mxl2aaaa-00000000");
    // The browser brought the old worker back: no second reload, one log line.
    const after = reloader({ ...store, readBuildFile: newer });
    expect(await after.it.check()).toBe("stuck");
    expect(await after.it.check()).toBe("stuck");
    expect(after.reload).not.toHaveBeenCalled();
    expect(after.log).toHaveBeenCalledTimes(1);
    // A build after that one is a new build: it reloads for it.
    const later = reloader({ ...store, readBuildFile: () => Promise.resolve("mxl3bbbb-11111111") });
    expect(await later.it.check()).toBe("reloading");
  });

  it("does not reload when it can't keep a note of the reload", async () => {
    const { it: dev, reload } = reloader({
      readBuildFile: () => Promise.resolve("mxl2aaaa-00000000"),
      rememberReloadFor: () => Promise.reject(new Error("storage is gone")),
    });
    expect(await dev.check()).toBe("stuck");
    expect(reload).not.toHaveBeenCalled();
  });

  it("does not reload if a draft page opened while it looked", async () => {
    let open = false;
    const { it: dev, reload } = reloader({
      readBuildFile: () => Promise.resolve("mxl2aaaa-00000000"),
      busy: () => open,
      lastReloadFor: () => {
        open = true;
        return Promise.resolve(null);
      },
    });
    expect(await dev.check()).toBe("waiting");
    expect(reload).not.toHaveBeenCalled();
  });

  it("holds off right after a worker restart, while open draft tabs have not reconnected", async () => {
    // No links yet (the worker has just started), but a draft tab is open.
    let links = 0;
    let tabs = 1;
    const { it: dev, reload } = reloader({
      readBuildFile: () => Promise.resolve("mxl2aaaa-00000000"),
      busy: () => Promise.resolve(links > 0 || tabs > 0),
    });
    expect(await dev.check()).toBe("waiting");
    links = 1;
    expect(await dev.check()).toBe("waiting");
    links = 0;
    tabs = 0;
    expect(await dev.check()).toBe("reloading");
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("counts a busy answer it can't get as busy", async () => {
    const { it: dev, reload } = reloader({
      readBuildFile: () => Promise.resolve("mxl2aaaa-00000000"),
      busy: () => Promise.reject(new Error("no tabs permission")),
    });
    expect(await dev.check()).toBe("waiting");
    expect(reload).not.toHaveBeenCalled();
  });
});
