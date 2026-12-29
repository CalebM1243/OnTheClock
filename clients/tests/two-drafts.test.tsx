import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { SleeperUserLeague } from "../src/core/api.gen";
import { App } from "../src/dashboard/app";
import { overlapLines } from "../src/dashboard/next-drafts";
import type { TextStore } from "../src/dashboard/remembered";
import type { ListedEspnLeague } from "../src/league/load";
import { DEFAULT_SETUP, saveSetup } from "../src/site/league-setup";
import { leftFor } from "../src/site/LeftToDo";
import { READY_KEY } from "../src/site/ready";

const NOW = new Date(2027, 7, 10, 12, 0, 0).getTime();
const DAY = 86_400_000;
const HOUR = 3_600_000;
const MINUTE = 60_000;

describe("two drafts that run into each other", () => {
  const two = (gap: number, start = NOW) =>
    overlapLines(
      [
        { leagueId: "b", start: start + gap },
        { leagueId: "a", start },
      ],
      "UTC",
    );

  it("are said at 2:59 apart and not at 3:01, across midnight too", () => {
    expect(two(3 * HOUR - MINUTE).size).toBe(2);
    expect(two(3 * HOUR + MINUTE).size).toBe(0);
    const late = two(HOUR, Date.UTC(2027, 7, 20, 23, 30));
    expect(late.get("a")).toBe("Your two drafts overlap: 11:30 PM and 12:30 AM");
    expect(late.get("b")).toBe(late.get("a"));
  });

  it("are not guessed at without a date", () => {
    expect(
      overlapLines([
        { leagueId: "a", start: null },
        { leagueId: "b", start: NOW },
      ]).size,
    ).toBe(0);
  });
});

class Store implements TextStore {
  readonly data = new Map<string, string>([
    ["ontheclock.dashboard.v1", JSON.stringify({ token: "league-token-0123456789" })],
  ]);
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

const espn: ListedEspnLeague = {
  leagueId: "77",
  name: "Office Legends",
  season: 2027,
  readAt: new Date(NOW).toISOString(),
  teams: 10,
  drafted: false,
  seasonOver: false,
  guillotine: false,
  leagueKind: null,
  pictures: {},
  slots: {},
  draftAt: NOW + 20 * DAY,
  draftSlot: 4,
  draftType: "snake",
};

const sleeper: SleeperUserLeague = {
  leagueId: "1180000000000000001",
  name: "Sunday Lights",
  teams: 12,
  guillotine: false,
  formatName: "",
  status: "pre_draft",
  draftId: "900001",
  draftStart: NOW + 20 * DAY + HOUR,
  season: "2027",
  previousLeagueId: null,
  lastSeason: false,
};

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: NOW });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("the Draft page with two drafts to come", () => {
  it("has the first open and the other a tap away, both saying they overlap", async () => {
    const nothing = (): undefined => undefined;
    render(
      <App
        serverUrl="https://draft.example"
        storage={new Store()}
        loadEspn={() => Promise.resolve({ kind: "ok", leagues: [espn] })}
        leagueUser="me"
        loadLeagues={() => Promise.resolve({ kind: "ok" as const, leagues: [sleeper] })}
        createClient={() => ({
          start: nothing,
          retry: nothing,
          stop: nothing,
          online: nothing,
          offline: nothing,
        })}
      />,
    );
    const first = within(await screen.findByRole("region", { name: "Office Legends" }));
    expect(await first.findByText(/Your two drafts overlap/)).toBeTruthy();
    expect(first.getByRole("button", { name: "Cheat sheet" })).toBeTruthy();
    const summary = await screen.findByText("Sunday Lights", { selector: "summary span" });
    const others = within(screen.getByRole("region", { name: "Your other drafts" }));
    expect(others.getByText(/Your two drafts overlap/)).toBeTruthy();
    expect(others.queryByRole("timer")).toBeNull();
    const fold = summary.closest("details") as HTMLDetailsElement;
    fold.open = true;
    fireEvent(fold, new Event("toggle"));
    expect((await others.findByRole("timer")).textContent).toContain("20 days");
    expect(others.getByRole("button", { name: "Open the draft" })).toBeTruthy();
    expect(others.getByRole("button", { name: "Cheat sheet" })).toBeTruthy();
    expect(others.getAllByText(/Your two drafts overlap/)).toHaveLength(1);
  });
});

describe("a folded draft's count", () => {
  it("counts the draft room the server knows was never read, as the opened card does", () => {
    const storage = new Store();
    saveSetup(storage, {
      ...DEFAULT_SETUP,
      source: { kind: "espn", id: "77", name: "Office Legends" },
      settingsRead: true,
      scoringChecked: true,
      slot: 4,
    });
    // The league has been read once: without that there is no count at all.
    storage.setItem(READY_KEY, JSON.stringify({ facts: { "espn:77": { readAt: NOW } } }));
    const of = { storage, league: "espn:77" };
    const without = leftFor(of);
    expect(without).not.toBeNull();
    expect(leftFor({ ...of, readings: { espn: null, sleeper: null } })).toBe((without ?? 0) + 1);
  });
});
