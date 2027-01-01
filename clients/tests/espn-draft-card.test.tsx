/** An ESPN draft to come has its own card on the Draft page (issue #2377). */
import { cleanup, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { SleeperUserLeague } from "../src/core/api.gen";
import { App, type AppProps } from "../src/dashboard/app";
import { espnDrafts, soonest } from "../src/dashboard/next-drafts";
import type { TextStore } from "../src/dashboard/remembered";
import type { ListedEspnLeague } from "../src/league/load";

const NOW = new Date(2027, 7, 10, 12, 0, 0).getTime();
const DAY = 86_400_000;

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

const espn = (extra: Partial<ListedEspnLeague> = {}): ListedEspnLeague => ({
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
  ...extra,
});

const sleeper: SleeperUserLeague = {
  leagueId: "1180000000000000001",
  name: "Sunday Lights",
  teams: 12,
  guillotine: false,
  formatName: "",
  status: "pre_draft",
  draftId: "900001",
  draftStart: NOW + 30 * DAY,
  season: "2027",
  previousLeagueId: null,
  lastSeason: false,
};

/** A device that has never opened Prep or chosen a platform. */
function open(leagues: readonly ListedEspnLeague[], props: Partial<AppProps> = {}) {
  const nothing = (): undefined => undefined;
  render(
    <App
      serverUrl="https://draft.example"
      storage={new Store()}
      loadEspn={() => Promise.resolve({ kind: "ok", leagues })}
      createClient={() => ({
        start: nothing,
        retry: nothing,
        stop: nothing,
        online: nothing,
        offline: nothing,
      })}
      {...props}
    />,
  );
}

const card = () => screen.findByRole("region", { name: "Office Legends" });

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: NOW });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("ESPN drafts to come", () => {
  it("has its name, countdown, spot and a way to practice on the first visit", async () => {
    open([espn()]);
    const found = within(await card());
    expect(found.getByRole("timer").textContent).toContain("20 days");
    expect(found.getByText(/You pick/).textContent).toContain("4th of 10");
    expect(found.getByRole("link", { name: "Practice this draft" })).toBeTruthy();
    expect(found.getByText(/with the extension on/)).toBeTruthy();
    expect(await screen.findByRole("region", { name: "Before draft night" })).toBeTruthy();
    expect(document.body.textContent).not.toContain("Get the extension");
  });

  it("says the order is not set, and leaves an auction without a spot", async () => {
    open([espn({ draftSlot: null, draftAt: null })]);
    const found = within(await card());
    expect(found.getByText("Draft order not set yet")).toBeTruthy();
    expect(found.getByRole("timer").textContent).toBe("No date yet");
    cleanup();
    open([espn({ draftType: "auction", draftSlot: null })]);
    expect(within(await card()).getByText("Auction draft")).toBeTruthy();
  });

  it("says a league drafts offline", async () => {
    open([espn({ draftType: "offline", draftSlot: null, draftAt: null })]);
    const found = within(await card());
    expect(found.getByText(/drafts offline/)).toBeTruthy();
    expect(found.queryByText("Draft order not set yet")).toBeNull();
  });

  it("puts the sooner draft first, whichever site it is on", async () => {
    const read = {
      leagueUser: "me",
      loadLeagues: () => Promise.resolve({ kind: "ok" as const, leagues: [sleeper] }),
    };
    open([espn()], read);
    await card();
    const others = await screen.findByRole("region", { name: "Your other drafts" });
    expect(within(others).getByRole("button", { name: /Sunday Lights/ })).toBeTruthy();
    cleanup();
    open([espn({ draftAt: NOW + 40 * DAY })], read);
    await screen.findByRole("region", { name: "Sunday Lights" });
    const later = await screen.findByRole("region", { name: "Your other drafts" });
    expect(within(later).getByRole("link", { name: /Office Legends/ })).toBeTruthy();
  });

  it("treats a date well past as no date, and leaves out a drafted league", () => {
    const [past] = espnDrafts([espn({ draftAt: NOW - 3 * DAY })], NOW);
    expect(past).toMatchObject({ start: null, due: NOW - 3 * DAY });
    expect(espnDrafts([espn({ drafted: true }), espn({ seasonOver: true })], NOW)).toEqual([]);
    const undated = espnDrafts([espn({ draftAt: null })], NOW);
    expect(soonest([...undated, ...espnDrafts([espn()], NOW)])[0]?.start).not.toBeNull();
  });

  it("shows the link box, not an error, when the list can't be read", async () => {
    open([], {
      loadEspn: () => Promise.resolve({ kind: "problem", message: "Something went wrong." }),
    });
    await waitFor(() => expect(screen.getByRole("textbox")).toBeTruthy());
    expect(screen.queryByRole("region", { name: "Office Legends" })).toBeNull();
  });
});
