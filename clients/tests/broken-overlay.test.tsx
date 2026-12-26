/** A panel that breaks on a draft page says so in its own box: the draft room's page goes
 * on, and the worker is told (#1345). */
import { waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { forgetReported } from "../src/core/reports";
import { HOST_ID, Overlay } from "../src/extension/overlay";
import type { ToWorker } from "../src/extension/protocol";

vi.mock("../src/ui/LivePanel", () => ({
  LivePanel: () => {
    const error = new TypeError("Pat Smith");
    error.stack = "TypeError: Pat Smith\n    at a (chrome-extension://abc/espn.js:1:2)";
    throw error;
  },
}));

afterEach(() => {
  vi.restoreAllMocks();
  document.body.replaceChildren();
  document.getElementById(HOST_ID)?.remove();
});

describe("the overlay with a broken panel", () => {
  it("offers a restart, leaves the page alone and tells the worker without the message", async () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    forgetReported();
    const room = document.createElement("p");
    room.id = "room";
    room.textContent = "the draft room";
    document.body.append(room);
    const said: ToWorker[] = [];
    const data: Record<string, unknown> = {};
    const overlay = new Overlay({
      document,
      href: () => "https://sleeper.com/draft/nfl/123",
      connect: () => ({
        postMessage: (message) => void said.push(message),
        disconnect: () => undefined,
        onMessage: () => undefined,
        onDisconnect: () => undefined,
      }),
      reports: { base: "chrome-extension://abc/", site: "sleeper" },
      storage: {
        get: () => Promise.resolve(data),
        set: (items) => Promise.resolve(void Object.assign(data, items)),
      },
      setInterval: () => 1,
      clearInterval: () => undefined,
      setTimeout: () => 1,
      clearTimeout: () => undefined,
    });
    overlay.start();
    await waitFor(() => expect(overlay.panel?.textContent).toContain("Restart the panel"));
    expect(document.getElementById("room")?.textContent).toBe("the draft room");
    // The first break comes before the port is open in some browsers; one after it counts.
    const reports = said.filter((message) => message.kind === "pageError");
    expect(reports).toEqual([
      {
        kind: "pageError",
        report: {
          page: "panel-sleeper",
          type: "TypeError",
          places: ["espn.js:1:2"],
          device: "computer",
        },
      },
    ]);
    expect(JSON.stringify(said)).not.toContain("Pat");
    overlay.stop();
  });
});
