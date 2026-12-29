/** Lineup, Waivers and Trades come in scripts of their own: This week opens without them. */
import { cleanup, render, screen } from "@testing-library/preact";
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

/** Fresh tabs whose Lineup script arrives only when `arrives()` says so. */
async function tabs(arrives: () => boolean = () => true) {
  vi.resetModules();
  vi.doMock("../src/league/Lineup", () => {
    if (!arrives()) throw new Error("Failed to fetch dynamically imported module");
    return { lineupPage: () => <p>The lineup</p> };
  });
  return import("../src/league/later-tabs");
}

beforeEach(() => {
  sessionStorage.clear();
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.doUnmock("../src/league/Lineup");
});

describe("a tab in a script of its own", () => {
  it("says what is opening, then shows the page", async () => {
    const { lineupTab } = await tabs();
    render(<>{lineupTab.panel(PROPS)}</>);
    expect(screen.getByRole("status").textContent).toContain("Opening your lineup");
    await screen.findByText("The lineup");
  });

  it("stands at once when the page waited for it", async () => {
    const { lineupTab, openingCode } = await tabs();
    await openingCode("lineup");
    render(<>{lineupTab.panel(PROPS)}</>);
    expect(screen.getByText("The lineup")).toBeTruthy();
  });

  it("never holds up a page that opens elsewhere, or for a script that is lost", async () => {
    const { lineupTab, openingCode } = await tabs(() => false);
    await openingCode("week");
    await openingCode("leagues");
    await openingCode("lineup");
    render(<>{lineupTab.panel(PROPS)}</>);
    expect((await screen.findByRole("alert")).textContent).toContain("your lineup");
  });
});

describe("a tab whose script never arrives", () => {
  it("reloads the page once, however often the other tabs load", async () => {
    const reload = vi.fn();
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true }));
    vi.stubGlobal("location", { pathname: "/app/league/", reload });
    for (let visit = 0; visit < 3; visit++) {
      const { lineupTab, loadTabs } = await tabs(() => false);
      await loadTabs(); // Waivers and Trades arrive
      render(<>{lineupTab.panel(PROPS)}</>);
      await screen.findByText(/The app was updated/);
      cleanup();
    }
    expect(reload).toHaveBeenCalledTimes(1);
  });
});

describe("the first download of the League page", () => {
  it("holds no tab, and nothing to choose a league with", async () => {
    const { readFileSync, existsSync } = await import("node:fs");
    const { dirname, resolve } = await import("node:path");
    const seen = new Set<string>();
    const queue = [resolve("src/league/main.tsx")];
    for (let file = queue.pop(); file !== undefined; file = queue.pop()) {
      if (seen.has(file)) continue;
      seen.add(file);
      const text = readFileSync(file, "utf8");
      for (const [, kind, from] of text.matchAll(
        /^(?:import|export)( type)?\s[^;]*?from "(\.[^"]+)";/gm,
      )) {
        if (kind !== undefined || from === undefined) continue;
        const path = resolve(dirname(file), from);
        const found = [path, `${path}.ts`, `${path}.tsx`].find(
          (name) => /\.\w+$/.test(name) && existsSync(name),
        );
        if (found !== undefined) queue.push(found);
      }
    }
    const names = [...seen].map((file) => file.replace(/^.*\/src\//, ""));
    expect(names).toContain("league/LeagueApp.tsx");
    for (const tab of [
      "ThisWeek",
      "LeagueChooser",
      "StartPage",
      "Lineup",
      "Waivers",
      "TradeAnalyzer",
      "PhoneAlerts",
    ])
      expect(names).not.toContain(`league/${tab}.tsx`);
  });
});
