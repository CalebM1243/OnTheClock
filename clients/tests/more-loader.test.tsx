/** Each page under More comes as a script of its own: what shows while it is on
 * its way, and when it doesn't arrive. */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { render as draw } from "preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { TabProps } from "../src/league/types";

const PROPS: TabProps = {
  serverUrl: "https://x.test",
  storage: { getItem: () => null, setItem: () => undefined },
  fetch: () => Promise.resolve({ status: 404, json: () => Promise.resolve({}) }),
  now: () => 0,
  token: "league-token-0123456789",
  onKey: () => undefined,
  platform: "sleeper",
};

/** A fresh loader whose script arrives only when `arrives()` says so. */
async function loader(arrives: () => boolean) {
  vi.resetModules();
  vi.doMock("../src/league/more-pages", () => {
    const luck = { id: "luck", panel: () => <p>The luck page</p> };
    const bring = () =>
      arrives()
        ? Promise.resolve(luck)
        : Promise.reject(new Error("Failed to fetch dynamically imported module"));
    return { PAGE_CODE: { luck: bring } };
  });
  vi.doMock("../src/league/more-styles", () => ({ MORE_CSS: ".x{}" }));
  return import("../src/league/more-loader");
}

const reload = vi.fn();
const reachable = vi.fn();
const real = globalThis.location;

beforeEach(() => {
  sessionStorage.clear();
  reload.mockClear();
  reachable.mockReset().mockResolvedValue({ ok: true });
  vi.stubGlobal("fetch", reachable);
  vi.stubGlobal("location", { pathname: real.pathname, reload });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.doUnmock("../src/league/more-pages");
  vi.doUnmock("../src/league/more-styles");
});

describe("MorePage", () => {
  it("shows a loading line, then the page with its styles", async () => {
    const { MorePage } = await loader(() => true);
    render(<MorePage {...PROPS} page="luck" />);
    expect(screen.getByRole("status").textContent).toContain("Opening this page");
    await screen.findByText("The luck page");
    expect(document.querySelector('style[data-later="more"]')?.textContent).toBe(".x{}");
  });

  it("shows the page when its script came between the first draw and the page's own ask", async () => {
    const { MorePage, loadMorePage } = await loader(() => true);
    const early = loadMorePage("luck"); // as a finger on the row under More does
    const box = document.body.appendChild(document.createElement("div"));
    // Drawn as the app draws it: the page's own ask runs a moment later, after the script.
    draw(<MorePage {...PROPS} page="luck" />, box);
    await early;
    await screen.findByText("The luck page");
    draw(null, box);
    box.remove();
  });

  it("reloads by itself once when the script is gone but the site answers", async () => {
    const { MorePage } = await loader(() => false);
    render(<MorePage {...PROPS} page="luck" />);
    await screen.findByText(/The app was updated/);
    expect(reload).toHaveBeenCalledTimes(1);
    cleanup();
    render(<MorePage {...PROPS} page="luck" />);
    await screen.findByText(/The app was updated/);
    expect(reload).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button", { name: "Reload" }));
    expect(reload).toHaveBeenCalledTimes(2);
  });

  it.each([
    ["no answer", () => Promise.reject(new Error("offline"))],
    ["a refusal", () => Promise.resolve({ ok: false })],
  ])("never reloads on a weak signal (%s), and tries again when asked", async (_, answer) => {
    reachable.mockImplementation(answer);
    let online = false;
    const { MorePage } = await loader(() => online);
    render(<MorePage {...PROPS} page="luck" />);
    await screen.findByText(/We couldn't load the luck page/);
    expect(reload).not.toHaveBeenCalled();
    online = true;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await screen.findByText("The luck page");
  });
});
