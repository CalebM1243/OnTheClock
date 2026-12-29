import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { REMEMBERED_KEY } from "../src/dashboard/remembered";
import { watchLeaving } from "../src/site/left-elsewhere";
import { SIGNED_IN_NOTE } from "../src/site/signed-in-note";

const data = new Map<string, string>();
const store = { getItem: (key: string) => data.get(key) ?? null };
const keyed = (token: string, draftId: string | null = null): string =>
  JSON.stringify({ token, draftId, slots: {} });

/** Another window writes (or removes) `key`. */
function elsewhere(key: string, newValue: string | null): void {
  const oldValue = data.get(key) ?? null;
  if (newValue === null) data.delete(key);
  else data.set(key, newValue);
  window.dispatchEvent(new StorageEvent("storage", { key, oldValue, newValue }));
}

describe("a page left open in another window", () => {
  const reload = vi.fn();
  let stop = (): void => undefined;
  beforeEach(() => {
    data.clear();
    data.set(REMEMBERED_KEY, keyed("key-0123456789abcdef"));
    reload.mockClear();
    stop = watchLeaving(window, store, reload);
  });
  afterEach(() => stop());

  it("is loaded again when the person signs out", () => {
    elsewhere(REMEMBERED_KEY, null);
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("is loaded again when a Google session ends", () => {
    data.set(SIGNED_IN_NOTE, "1");
    elsewhere(SIGNED_IN_NOTE, null);
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("is loaded again when someone else's key is put in", () => {
    elsewhere(REMEMBERED_KEY, keyed("key-fedcba9876543210"));
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("is loaded again when the browser's storage is cleared", () => {
    data.clear();
    window.dispatchEvent(new StorageEvent("storage", { key: null }));
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("stays as it is for a draft followed, a sign-in and anything else saved there", () => {
    elsewhere(REMEMBERED_KEY, keyed("key-0123456789abcdef", "1180208371531350016"));
    elsewhere(SIGNED_IN_NOTE, "1");
    elsewhere("ontheclock.league.v1", null);
    expect(reload).not.toHaveBeenCalled();
  });

  it("asks when the browser wakes a page it had put to sleep", () => {
    const shown = (persisted: boolean): Event =>
      Object.assign(new Event("pageshow"), { persisted });
    window.dispatchEvent(new Event("pagehide"));
    window.dispatchEvent(shown(true));
    expect(reload).not.toHaveBeenCalled();
    window.dispatchEvent(new Event("pagehide"));
    data.clear();
    window.dispatchEvent(shown(false)); // a fresh load has read it all anew
    expect(reload).not.toHaveBeenCalled();
    window.dispatchEvent(shown(true));
    expect(reload).toHaveBeenCalledTimes(1);
  });
});
