/** tests/e2e/browser.mjs: which engine a browser check launches (OTC_ENGINE). */
import { describe, expect, it, vi } from "vitest";

import { existsSync, statSync } from "node:fs";

import type { BrowserContext } from "playwright-core";

import { contextWithStore, engineName } from "./e2e/browser.mjs";

describe("engineName", () => {
  it("is chromium unless OTC_ENGINE says otherwise", () => {
    expect(engineName({})).toBe("chromium");
    expect(engineName({ OTC_ENGINE: "chromium" })).toBe("chromium");
    expect(engineName({ OTC_ENGINE: "webkit" })).toBe("webkit");
  });

  it("refuses a name it does not know, so a typo cannot quietly run Chromium", () => {
    expect(() => engineName({ OTC_ENGINE: "safari" })).toThrow(/OTC_ENGINE/);
    expect(() => engineName({ OTC_ENGINE: "" })).toThrow(/OTC_ENGINE/);
  });
});

describe("a context that keeps what it fetched", () => {
  const usual = { usual: true } as unknown as BrowserContext;
  const own = { own: true } as unknown as BrowserContext;
  const settings = { viewport: { width: 390, height: 844 } };

  it("is the browser's usual one in Chromium, which keeps a store for it", async () => {
    const newContext = vi.fn(() => Promise.resolve(usual));
    const launch = vi.fn(() => Promise.resolve(own));
    for (const env of [{}, { OTC_ENGINE: "chromium" }]) {
      expect(await contextWithStore({ newContext }, settings, env, launch)).toBe(usual);
    }
    expect(newContext).toHaveBeenCalledWith(settings);
    expect(launch).not.toHaveBeenCalled();
  });

  it("has a folder of its own in WebKit, whose usual context is a private window", async () => {
    const newContext = vi.fn(() => Promise.resolve(usual));
    const folders: string[] = [];
    const launch = vi.fn((folder: string) => {
      folders.push(folder);
      return Promise.resolve(own);
    });
    const env = { OTC_ENGINE: "webkit" };
    expect(await contextWithStore({ newContext }, settings, env, launch)).toBe(own);
    expect(await contextWithStore({ newContext }, settings, env, launch)).toBe(own);
    expect(newContext).not.toHaveBeenCalled();
    expect(launch).toHaveBeenCalledWith(folders[0], settings);
    // A new, empty folder each time: one visitor never finds another's store.
    expect(new Set(folders).size).toBe(2);
    for (const folder of folders) {
      expect(existsSync(folder)).toBe(true);
      expect(statSync(folder).isDirectory()).toBe(true);
    }
  });

  it("refuses an engine it does not know", async () => {
    const newContext = vi.fn(() => Promise.resolve(usual));
    await expect(contextWithStore({ newContext }, {}, { OTC_ENGINE: "safari" })).rejects.toThrow(
      /OTC_ENGINE/,
    );
  });
});
