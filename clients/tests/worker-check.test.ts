import { describe, expect, it, vi } from "vitest";

import { askConsent } from "../src/extension/consent";
import {
  reloadOldWorker,
  reopenAfterReload,
  WORKER_RELOAD_KEY,
  type WorkerCheckDeps,
} from "../src/extension/worker-check";

function setup(answer: () => Promise<unknown>, build: string | null = "new") {
  const data: Record<string, unknown> = {};
  const reload = vi.fn();
  const deps: WorkerCheckDeps = {
    build,
    ask: answer,
    storage: {
      get: () => Promise.resolve({ ...data }),
      set: (items) => Promise.resolve(void Object.assign(data, items)),
    },
    reload,
  };
  return { deps, data, reload };
}

describe("a worker left over from before an update", () => {
  it.each([
    ["answers nothing", () => Promise.resolve(undefined)],
    ["cannot be asked", () => Promise.reject(new Error("Receiving end does not exist"))],
    ["is an older build", () => Promise.resolve({ agreed: true, build: "old" })],
  ])("is reloaded once when it %s", async (_name, answer) => {
    const { deps, reload } = setup(answer);
    expect(await reloadOldWorker(deps)).toBe(true);
    expect(await reloadOldWorker(deps)).toBe(false);
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("is left alone when it is this build, or in a build that needs no check", async () => {
    const same = setup(() => Promise.resolve({ agreed: false, build: "new" }));
    expect(await reloadOldWorker(same.deps)).toBe(false);
    const store = setup(() => Promise.resolve(undefined), null);
    expect(await reloadOldWorker(store.deps)).toBe(false);
    expect(same.reload).not.toHaveBeenCalled();
    expect(store.reload).not.toHaveBeenCalled();
  });

  it("is not reloaded when the mark can't be kept", async () => {
    const { deps, reload } = setup(() => Promise.resolve(undefined));
    const storage = { ...deps.storage, set: () => Promise.reject(new Error("full")) };
    expect(await reloadOldWorker({ ...deps, storage })).toBe(false);
    expect(reload).not.toHaveBeenCalled();
  });

  it("has the new worker open the settings page again, once", async () => {
    const { deps, data } = setup(() => Promise.resolve(undefined));
    await reloadOldWorker(deps);
    expect(await reopenAfterReload("old", deps.storage)).toBe(false);
    expect(await reopenAfterReload("new", deps.storage)).toBe(true);
    expect(await reopenAfterReload("new", deps.storage)).toBe(false);
    expect(data[WORKER_RELOAD_KEY]).toEqual({ build: "new", open: false });
  });

  it("is told apart from a worker that says no, and from a page cut off from it", async () => {
    expect(await askConsent(() => Promise.resolve(undefined))).toBe("old");
    expect(await askConsent(() => Promise.resolve({ agreed: false }))).toBe(false);
    expect(await askConsent(() => Promise.reject(new Error("context invalidated")))).toBe(false);
  });
});
