/**
 * A wait that never ends offers Try again after 15 seconds on the Waivers panels and the
 * ESPN league list, and a pickup check that is lost says so (issue #1007). Time is moved
 * by hand: no test waits for real.
 */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { LeagueApp } from "../src/league/LeagueApp";
import { ESPN_CHOICE_KEY, savePlatform, type LeagueFetch } from "../src/league/load";
import { COUNT_KEY } from "../src/league/league-count";
import { STUCK_AFTER_MS } from "../src/league/Loading";
import { startOn } from "./more-tabs";
import { loadTabs } from "../src/league/later-tabs";

// Time stands still in these tests: the tabs are here from the start.
beforeAll(loadTabs);

const TOKEN = "league-token-0123456789";
const LEAGUE = "1180208371531350016";

beforeEach(() => {
  vi.useFakeTimers({
    toFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval", "Date"],
  });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

async function time(ms: number): Promise<void> {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

function answer(status: number, body: unknown = {}) {
  return { status, json: () => Promise.resolve(body) };
}

function open(platform: "sleeper" | "espn", fetch: LeagueFetch): void {
  const store = new Map<string, string>();
  const storage = {
    getItem: (k: string) => store.get(k) ?? null,
    setItem: (k: string, v: string) => void store.set(k, v),
  };
  storage.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
  storage.setItem(COUNT_KEY, JSON.stringify({ n: 1, at: Date.now() })); // counted already
  if (platform === "sleeper") {
    storage.setItem(
      "ontheclock.league.v1",
      JSON.stringify({ leagueId: LEAGUE, username: "me", name: "Test league" }),
    );
  } else {
    savePlatform(storage, "espn");
    storage.setItem(ESPN_CHOICE_KEY, "1249989");
  }
  const answered: LeagueFetch = (url, init) =>
    url.endsWith("/format") ? Promise.resolve(answer(404)) : fetch(url, init);
  render(
    <LeagueApp
      serverUrl="https://x.test"
      storage={storage}
      fetch={answered}
      now={() => Date.now()}
      tabHistory={startOn("waivers")}
    />,
  );
}

const hangs = (): ReturnType<LeagueFetch> => new Promise(() => undefined);

describe("Try again on a wait that never ends (#1007)", () => {
  it("Sleeper Waivers: the button comes at 15 seconds and sends one more plain request", async () => {
    const urls: string[] = [];
    open("sleeper", (url) => {
      // Only the tab's own read is the page's wait. The circles' pictures and the chooser's
      // league lists are asked for too, when their code has arrived, which may be sooner or
      // later than the 15 seconds.
      if (url.includes("/waivers")) urls.push(url);
      return hangs();
    });
    await time(0);
    await time(STUCK_AFTER_MS - 1);
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
    expect(urls).toHaveLength(1);
    await time(1);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await time(0);
    expect(urls).toHaveLength(2);
    // Not the "read the news again now" request a tap on Refresh sends.
    expect(urls.every((url) => !url.includes("refresh=true"))).toBe(true);
  });

  it("ESPN Waivers: the button sends a second request for the league's advice", async () => {
    const urls: string[] = [];
    open("espn", (url) => {
      urls.push(url);
      if (url.endsWith("/api/v1/espn/leagues")) {
        return Promise.resolve(
          answer(200, [{ leagueId: "1249989", season: 2026, readAt: "2026-12-27T15:00:00Z" }]),
        );
      }
      return hangs();
    });
    await time(0); // the league list is in and the advice request is out
    await time(STUCK_AFTER_MS);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await time(0);
    expect(urls.filter((url) => url.endsWith("/waivers"))).toHaveLength(2);
  });

  it("ESPN league list: the button asks for the list again", async () => {
    const urls: string[] = [];
    open("espn", (url) => {
      urls.push(url);
      return hangs();
    });
    await time(0);
    await time(STUCK_AFTER_MS);
    const before = urls.filter((url) => url.endsWith("/api/v1/espn/leagues")).length;
    fireEvent.click(screen.getAllByRole("button", { name: "Try again" })[0] as HTMLElement);
    await time(0);
    expect(urls.filter((url) => url.endsWith("/api/v1/espn/leagues"))).toHaveLength(before + 1);
  });

  it("after a tap the first-look line starts over, and the button waits 15 seconds again", async () => {
    open("sleeper", hangs);
    await time(0);
    await time(STUCK_AFTER_MS);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await time(0);
    const line = (): string => document.querySelector("[data-loading]")?.textContent ?? "";
    expect(line()).not.toContain("The first look can take");
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
    await time(3000);
    expect(line()).toContain("The first look can take");
  });
});
