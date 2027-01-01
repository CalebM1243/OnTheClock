/** The number on the app's icon (issue #2041): the sum over leagues, jobs whose time has
 * passed, sign-out, the switch, and browsers that can't or won't. */
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  BADGE_KEY,
  badgeOn,
  clearJobs,
  jobsWaiting,
  keepLeagues,
  setJobs,
  switchBadge,
} from "../src/site/app-badge";
import { clearSavedLeague } from "../src/site/saved-league";

const NOW = 1_800_000_000_000;

function store(broken = false) {
  const kept = new Map<string, string>();
  const no = (): never => {
    throw new Error("blocked");
  };
  return {
    getItem: (key: string) => (broken ? no() : (kept.get(key) ?? null)),
    setItem: (key: string, value: string) => (broken ? no() : void kept.set(key, value)),
    removeItem: (key: string) => void kept.delete(key),
  };
}

const badger = () => ({
  setAppBadge: vi.fn((_n: number) => Promise.resolve()),
  clearAppBadge: vi.fn(() => Promise.resolve()),
});

afterEach(() => vi.unstubAllGlobals());

describe("the number on the app's icon", () => {
  it("adds up the leagues, and takes the number off at none", () => {
    const [s, b] = [store(), badger()];
    setJobs(s, "sleeper:1", [null, NOW + 1000], NOW, b);
    setJobs(s, "espn:2", [null], NOW, b);
    expect(b.setAppBadge).toHaveBeenLastCalledWith(3);
    setJobs(s, "sleeper:1", [], NOW, b);
    expect(b.setAppBadge).toHaveBeenLastCalledWith(1);
    setJobs(s, "espn:2", [], NOW, b);
    expect(b.clearAppBadge).toHaveBeenCalled();
  });

  it("drops a job once its time has passed, but not one listed as past", () => {
    const [s, b] = [store(), badger()];
    setJobs(s, "sleeper:1", [NOW + 1000, NOW - 1000, null], NOW, b);
    expect(jobsWaiting(s, NOW)).toBe(3);
    expect(jobsWaiting(s, NOW + 2000)).toBe(2);
  });

  it("forgets a league that is gone", () => {
    const [s, b] = [store(), badger()];
    setJobs(s, "sleeper:1", [null], NOW, b);
    setJobs(s, "sleeper:2", [null], NOW, b);
    keepLeagues(s, ["sleeper:2"], NOW, b);
    expect(jobsWaiting(s, NOW)).toBe(1);
  });

  it("is cleared at sign-out, and by forgetting the saved league", () => {
    const [s, b] = [store(), badger()];
    vi.stubGlobal("navigator", b);
    setJobs(s, "sleeper:1", [null], NOW, b);
    clearJobs(s);
    expect(jobsWaiting(s, NOW)).toBe(0);
    setJobs(s, "sleeper:1", [null], NOW, b);
    b.clearAppBadge.mockClear();
    clearSavedLeague(s, null);
    expect(jobsWaiting(s, NOW)).toBe(0);
    expect(b.clearAppBadge).toHaveBeenCalled();
  });

  it("shows nothing switched off, and tells the worker", async () => {
    const [s, b] = [store(), badger()];
    const marks = new Set<string>();
    vi.stubGlobal("caches", {
      open: () =>
        Promise.resolve({
          put: (at: string) => Promise.resolve(void marks.add(at)),
          delete: (at: string) => Promise.resolve(marks.delete(at)),
        }),
    });
    setJobs(s, "sleeper:1", [null], NOW, b);
    await switchBadge(s, false, NOW, b);
    expect(badgeOn(s)).toBe(false);
    expect(b.clearAppBadge).toHaveBeenCalled();
    expect([...marks]).toEqual(["/app/no-badge"]);
    b.setAppBadge.mockClear();
    setJobs(s, "sleeper:1", [null], NOW, b);
    vi.stubGlobal("navigator", b);
    clearJobs(s);
    expect(badgeOn(s)).toBe(false);
    expect(b.setAppBadge).not.toHaveBeenCalled();
    await switchBadge(s, true, NOW, b);
    expect(marks.size).toBe(0);
  });

  it("does nothing without support, with storage blocked, or when refused", () => {
    const s = store();
    setJobs(s, "sleeper:1", [null], NOW, {});
    expect(s.getItem(BADGE_KEY)).toBeNull();
    const b = badger();
    expect(() => setJobs(store(true), "sleeper:1", [null], NOW, b)).not.toThrow();
    expect(b.setAppBadge).not.toHaveBeenCalled();
    b.setAppBadge.mockImplementation(() => Promise.reject(new Error("not allowed")));
    expect(() => setJobs(s, "sleeper:1", [null], NOW, b)).not.toThrow();
  });
});
