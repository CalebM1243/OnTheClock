/**
 * The League page tells a screen reader that a page is ready, and where it is (issue #1204):
 * one status line that is always there says "Lineup ready" when the answer arrives, "Up to
 * date" after Refresh, and nothing for a failed read, a page the person left, or the alerts
 * card below the lineup, which is drawn only once the lineup has arrived.
 */
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeAll, describe, expect, it } from "vitest";

import type { LineupOut } from "../src/core/api.gen";
import { LeagueApp } from "../src/league/LeagueApp";
import { savePlatform, type LeagueFetch } from "../src/league/load";
import type { PushBrowser } from "../src/league/phone-alerts";
import { startOn } from "./more-tabs";
import { loadTabs } from "../src/league/later-tabs";

// Time stands still in these tests: the tabs are here from the start.
beforeAll(loadTabs);

afterEach(cleanup);

const LINEUP = {
  week: 16,
  team: "Little Lambs",
  autoSubs: [],
  opponent: "Rams",
  noOdds: null,
  notes: [],
  startersKnown: true,
  fine: false,
  oddsSet: 0.5,
  oddsBest: 0.5,
  oddsIfTheyFix: null,
  pointsSet: 100,
  pointsBest: 100,
  weeklySource: "sleeper",
  opponentPoints: 100,
  holes: [],
  changes: [],
  upside: null,
  closeCalls: [],
  best: [],
  projectionsAt: "2026-12-27T15:50:00Z",
  rainPending: false,
} as LineupOut;

const ALERTS = {
  available: true,
  reason: null,
  publicKey: "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORc",
  devices: 0,
  leagues: [],
  allLeagues: null,
  allWaivers: false,
  leftOut: [],
};

const PUSH: PushBrowser = {
  ios: false,
  installed: false,
  supported: true,
  blocked: () => false,
  current: () => Promise.resolve(null),
  subscribe: () => Promise.reject(new Error("no")),
  onTestArrived: () => () => undefined,
  unsubscribe: () => Promise.resolve(),
};

type Reply = { status: number; body: unknown };

/** A League page whose lineup answer is chosen by the test, and held until it says so. */
function page(start: string) {
  const store = new Map<string, string>();
  const storage = {
    getItem: (k: string) => store.get(k) ?? null,
    setItem: (k: string, v: string) => void store.set(k, v),
  };
  storage.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: "league-token-0123456789" }));
  savePlatform(storage, "espn");
  storage.setItem("ontheclock.league.espn.v1", "1249989");
  const waiting: Array<(reply: Reply) => void> = [];
  const fetch: LeagueFetch = (url) => {
    const reply = (status: number, body: unknown) =>
      Promise.resolve({ status, json: () => Promise.resolve(body) });
    if (url.endsWith("/api/v1/espn/leagues")) {
      return reply(200, [{ leagueId: "1249989", season: 2026, readAt: "2026-12-27T15:00:00Z" }]);
    }
    if (url.includes("/api/v1/alerts")) return reply(200, ALERTS);
    if (url.includes("/lineup")) {
      return new Promise((done) =>
        waiting.push((r) => done({ status: r.status, json: () => Promise.resolve(r.body) })),
      );
    }
    return reply(404, {});
  };
  const shown = render(
    <LeagueApp
      serverUrl="https://x.test"
      storage={storage}
      fetch={fetch}
      now={() => Date.now()}
      tabHistory={startOn(start)}
      push={PUSH}
    />,
  );
  const answer = (r: Reply = { status: 200, body: LINEUP }): void => {
    const next = waiting.shift();
    if (next === undefined) throw new Error("no lineup read is waiting");
    void act(() => next(r));
  };
  return { ...shown, answer, waiting };
}

const line = (): string => document.querySelector("[data-ready-line]")?.textContent ?? "";
const settle = (ms = 80): Promise<void> => new Promise((done) => setTimeout(done, ms));

describe("the page is ready", () => {
  it("says so once the lineup has arrived, in a line that was there before", async () => {
    const { answer } = page("lineup");
    const before = document.querySelector("[data-ready-line]");
    expect(before?.getAttribute("role")).toBe("status");
    expect(line()).toBe("");
    answer();
    await waitFor(() => expect(line()).toBe("Lineup ready"));
    expect(document.querySelector("[data-ready-line]")).toBe(before);
  });

  it("says nothing when the read failed: the error is already an alert", async () => {
    const { answer } = page("lineup");
    answer({ status: 500, body: {} });
    await screen.findByRole("alert");
    await settle();
    expect(line()).toBe("");
  });

  it("says nothing for a page the person left while it loaded", async () => {
    const { answer } = page("lineup");
    fireEvent.click(screen.getByRole("button", { name: "Waivers" }));
    answer();
    await settle();
    expect(line()).not.toBe("Lineup ready");
  });

  it("says 'Up to date' after Refresh when nothing is new", async () => {
    const { answer, waiting } = page("lineup");
    answer();
    await waitFor(() => expect(line()).toBe("Lineup ready"));
    await settle(1100);
    fireEvent.click(await screen.findByRole("button", { name: "Refresh" }));
    await waitFor(() => expect(waiting.length).toBe(1));
    answer();
    await waitFor(() => expect(line()).toBe("Up to date"));
  });
});

describe("the list under Switch league", () => {
  it("has its own loading line, which says nothing about the page", async () => {
    const shown = page("lineup");
    await waitFor(() => expect(shown.waiting).toHaveLength(1));
    shown.answer();
    await waitFor(() => expect(line()).toBe("Lineup ready"));
    // The words are emptied before they are said again: what is said from here on.
    const said: string[] = [];
    new MutationObserver(() => said.push(line())).observe(
      document.querySelector("[data-ready-line]")!,
      { childList: true, characterData: true, subtree: true },
    );
    fireEvent.click(screen.getByRole("button", { name: "Switch league" }));
    expect(document.querySelector("#otl-chooser [data-loading]")).not.toBeNull();
    await screen.findByText("Add a league");
    await settle();
    expect(said).toEqual([]);
  });
});

describe("the alerts card on Lineup", () => {
  it("is not drawn while the lineup loads, so it is never the only heading", async () => {
    const { answer } = page("lineup");
    await settle();
    expect(screen.queryByRole("heading", { name: /Phone alerts/ })).toBeNull();
    answer();
    expect(await screen.findByRole("heading", { name: /Phone alerts/ })).toBeTruthy();
  });

  it("stays away when the lineup fails, so the page shows one failure (#1551)", async () => {
    const { answer } = page("lineup");
    answer({ status: 500, body: {} });
    expect(await screen.findByText(/We couldn.t load your lineup/)).toBeTruthy();
    await settle();
    expect(screen.queryByRole("heading", { name: /Phone alerts/ })).toBeNull();
    expect(screen.getAllByRole("button", { name: "Try again" })).toHaveLength(1);
  });
});
