import { afterEach, describe, expect, it, vi } from "vitest";

import type { OverlayDeps } from "../src/extension/overlay";

const seen: OverlayDeps[] = [];

vi.mock("../src/extension/overlay", () => ({
  Overlay: class {
    constructor(deps: OverlayDeps) {
      seen.push(deps);
    }
    start(): void {}
  },
}));
vi.mock("../src/extension/espn-capture", () => ({
  EspnCapture: class {
    readonly room = {};
    readonly feedId = null;
    readonly slot = null;
    readonly notice = "Still reading.";
    begin(): void {}
  },
}));

describe("the ESPN draft page's content script", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("gives the panel what the capture has to say", async () => {
    vi.stubGlobal("chrome", {
      runtime: {
        getManifest: () => ({ version: "1" }),
        getURL: () => "chrome-extension://abc/",
        sendMessage: () => Promise.resolve({ agreed: true }),
      },
      storage: { sync: {}, onChanged: { addListener: () => undefined } },
    });
    await import("../src/extension/espn-content");
    await vi.waitFor(() => expect(seen[0]?.notice?.()).toBe("Still reading."));
  });
});
