/** The "keep my ESPN leagues current when Chrome is closed" switch (keep-running.ts). */
import { describe, expect, it, vi } from "vitest";

import {
  DENIED_TEXT,
  FAILED_TEXT,
  isOn,
  switchShown,
  turnOff,
  turnOn,
  type KeepRunningDeps,
} from "../src/extension/keep-running";

/** A permission that Chrome grants or refuses, and the order of the calls made. */
function chrome(over: { grant?: boolean; granted?: boolean; keeps?: boolean } = {}) {
  const calls: string[] = [];
  const state = { granted: over.granted ?? false };
  const deps: KeepRunningDeps = {
    contains: () => {
      calls.push("contains");
      return Promise.resolve(state.granted);
    },
    request: () => {
      calls.push("request");
      if (over.grant !== false) state.granted = true;
      return Promise.resolve(over.grant !== false);
    },
    remove: () => {
      calls.push("remove");
      if (over.keeps !== true) state.granted = false;
      return Promise.resolve(over.keeps !== true);
    },
  };
  return { deps, calls, state };
}

describe("turning the switch on", () => {
  it("asks Chrome first of all, from the click, and is on when it says yes", async () => {
    const c = chrome();
    expect(await turnOn(c.deps)).toEqual({ on: true, message: "" });
    expect(c.calls).toEqual(["request"]);
    expect(c.state.granted).toBe(true);
  });

  it("stays off, with a line saying so, when the person says no", async () => {
    const c = chrome({ grant: false });
    expect(await turnOn(c.deps)).toEqual({ on: false, message: DENIED_TEXT });
    expect(c.state.granted).toBe(false);
  });

  it("stays off when Chrome throws, and says it could not", async () => {
    const deps: KeepRunningDeps = {
      contains: () => Promise.resolve(false),
      request: () => Promise.reject(new Error("no gesture")),
      remove: vi.fn(),
    };
    expect(await turnOn(deps)).toEqual({ on: false, message: FAILED_TEXT });
  });
});

describe("turning the switch off", () => {
  it("gives the permission back", async () => {
    const c = chrome({ granted: true });
    expect(await turnOff(c.deps)).toEqual({ on: false, message: "" });
    expect(c.calls).toContain("remove");
    expect(c.state.granted).toBe(false);
  });

  it("stays on, saying so, when Chrome keeps the permission", async () => {
    const c = chrome({ granted: true, keeps: true });
    expect(await turnOff(c.deps)).toEqual({ on: true, message: FAILED_TEXT });
  });

  it("is off even when Chrome throws if the permission is gone anyway", async () => {
    const deps: KeepRunningDeps = {
      contains: () => Promise.resolve(false),
      request: vi.fn(),
      remove: () => Promise.reject(new Error("x")),
    };
    expect(await turnOff(deps)).toEqual({ on: false, message: "" });
  });
});

describe("the switch's state and where it is shown", () => {
  it("is on only while the permission is granted, and off if Chrome can't say", async () => {
    expect(await isOn(chrome({ granted: true }).deps)).toBe(true);
    expect(await isOn(chrome().deps)).toBe(false);
    expect(
      await isOn({
        contains: () => Promise.reject(new Error("x")),
        request: vi.fn(),
        remove: vi.fn(),
      }),
    ).toBe(false);
  });

  it("is shown when a league is kept up to date, or the permission is on", () => {
    expect(switchShown([], false, true)).toBe(false);
    expect(switchShown([{ stopped: true }], false, true)).toBe(false);
    expect(switchShown([{ stopped: true }, { stopped: false }], false, true)).toBe(true);
    expect(switchShown([], true, true)).toBe(true);
  });

  it("goes away when the ESPN reading is switched off", () => {
    expect(switchShown([{ stopped: false }], true, false)).toBe(false);
  });
});
