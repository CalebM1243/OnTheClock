/** The Draft page before a draft (#1421): the countdown, what is left, the folded link box. */
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { SleeperUserLeague } from "../src/core/api.gen";
import { App, type AppProps } from "../src/dashboard/app";
import { countdown } from "../src/dashboard/countdown";
import { pickNumber } from "../src/site/pick-number";
import { LOBBY_CSS } from "../src/dashboard/lobby.styles";
import type { TextStore } from "../src/dashboard/remembered";
import type { DraftDay } from "../src/league/draft-day";
import { readState } from "../src/league/draft-state";
import { DEFAULT_SETUP, saveSetup } from "../src/site/league-setup";
import { rememberFacts } from "../src/site/ready";

const SECOND = 1000;
const MINUTE = 60 * SECOND;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;
/** Noon, so that some hours either way stay on the same day in any time zone near ours. */
const NOW = new Date(2027, 7, 25, 12, 0, 0).getTime();
const MINE = "1180000000000000001";
const OTHER = "1180000000000000002";
const TOKEN = "league-token-0123456789";

class Store implements TextStore {
  readonly data = new Map<string, string>([
    ["ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN })],
  ]);
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

const league = (
  extra: Partial<SleeperUserLeague> & { draftStart?: number | null; formatName?: string } = {},
): SleeperUserLeague => ({
  leagueId: MINE,
  name: "Sunday Lights",
  teams: 12,
  guillotine: false,
  formatName: "",
  status: "pre_draft",
  draftId: "900001",
  draftStart: null,
  season: "2027",
  previousLeagueId: null,
  lastSeason: false,
  ...extra,
});

/** The setup a prep page kept for the league, with its spot. */
function keptSetup(store: Store, slot: number, more: Partial<typeof DEFAULT_SETUP> = {}): void {
  saveSetup(store, {
    ...DEFAULT_SETUP,
    settingsRead: true,
    scoringChecked: true,
    teams: 12,
    slot,
    source: { kind: "sleeper", id: MINE },
    ...more,
  });
  rememberFacts(store, `sleeper:${MINE}`, { dateMs: null, readAt: NOW, drafted: false });
}

interface Shown {
  readonly store: Store;
  readonly followed: string[];
}

function open(
  leagues: readonly SleeperUserLeague[],
  slot: number | null,
  props: Partial<AppProps> = {},
): Shown {
  const store = (props.storage as Store | undefined) ?? new Store();
  if (props.storage === undefined) keptSetup(store, slot ?? 0);
  const followed: string[] = [];
  const nothing = (): undefined => undefined;
  render(
    <App
      serverUrl="https://draft.example"
      storage={store}
      leagueId={MINE}
      leagueUser="me"
      readLeague={() =>
        Promise.resolve({
          state: { kind: "pre-draft", draftId: "900001" },
          name: "Sunday Lights",
          draftSlot: slot,
        })
      }
      loadLeagues={() => Promise.resolve({ kind: "ok", leagues })}
      createClient={(options) => {
        followed.push(options.draftId);
        return { start: nothing, retry: nothing, stop: nothing, online: nothing, offline: nothing };
      }}
      {...props}
    />,
  );
  return { store, followed };
}

const main = () => screen.findByRole("button", { name: "Open the draft" });
const figure = () => screen.getByRole("timer").textContent;
const fold = () => document.querySelector("details.otd-other") as HTMLDetailsElement;

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: NOW });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("the countdown", () => {
  const says = (left: number | null, onNow = false): string => {
    const shown = countdown(left === null ? null : NOW + left, onNow, NOW);
    return shown.words || shown.parts.map((p) => `${p.number} ${p.unit}`.trim()).join(" ");
  };

  it.each([
    [14 * DAY, "14 days"],
    [DAY, "1 day"],
    [DAY - SECOND, "23 h 59 min"],
    [3 * HOUR + 20 * MINUTE, "3 h 20 min"],
    [HOUR, "1 h 0 min"],
    [HOUR - SECOND, "59:59"],
    [9 * MINUTE + 41 * SECOND, "9:41"],
    [SECOND, "0:01"],
    [1, "0:01"],
    [0, "Starting now"],
    [-9 * MINUTE, "Starting now"],
    [-10 * MINUTE, "Not started yet"],
    [-40 * DAY, "Not started yet"],
    [null, "No date yet"],
  ])("with %s ms to go says %s", (left, words) => {
    expect(says(left)).toBe(words);
  });

  it("never says 0 days, on the day the clocks fall back too", () => {
    const zone = process.env["TZ"];
    process.env["TZ"] = "America/Chicago";
    try {
      // 24 hours from half past midnight is still the same day there: that day has 25.
      const now = new Date(2027, 10, 7, 0, 30).getTime();
      expect(countdown(now + DAY + MINUTE, false, now).parts.map((p) => p.unit)).toEqual([
        "h",
        "min",
      ]);
    } finally {
      if (zone === undefined) delete process.env["TZ"];
      else process.env["TZ"] = zone;
    }
  });

  it("says a draft is on, whatever its date was", () => {
    expect(says(5 * HOUR, true)).toBe("On now");
    expect(says(null, true)).toBe("On now");
  });

  it("changes each second only in the last hour, and stops when nothing is to come", () => {
    const next = (left: number | null) =>
      countdown(left === null ? null : NOW + left, false, NOW).next;
    expect(next(9 * MINUTE)).toBeLessThanOrEqual(SECOND);
    expect(next(3 * HOUR + 30 * SECOND)).toBe(30 * SECOND + 1);
    expect(next(5 * DAY)).toBe(MINUTE);
    expect(next(null)).toBeNull();
    expect(next(-DAY)).toBeNull();
  });
});

describe("the card about the next draft", () => {
  it("says the league, how long, when, the spot, and opens the draft", async () => {
    const start = NOW + 14 * DAY;
    const { followed } = open([league({ draftStart: start })], 3);
    const button = await main();
    expect(screen.getByRole("heading", { name: "Sunday Lights" })).toBeTruthy();
    expect(figure()).toBe("Draft in 14 days");
    expect(screen.getByText(/^Starts Wed, Sep 8, 12:00 PM/)).toBeTruthy();
    expect(document.querySelector(".otd-spot")?.textContent).toBe("You pick 3rd of 12");
    fireEvent.click(button);
    await waitFor(() => expect(followed).toEqual(["900001"]));
  });

  it("leads with practice until the draft's own day, with opening it still there", async () => {
    const links = () => document.querySelector(".otd-lead-go a.otd-follow-league");
    open([league({ draftStart: NOW + 14 * DAY })], 3);
    expect((await main()).classList.contains("otd-follow-league")).toBe(false);
    expect(links()?.textContent).toBe("Practice this draft");
    expect(links()?.getAttribute("href")).toContain(MINE);
    cleanup();
    open([league({ draftStart: NOW + 3 * HOUR })], 3);
    expect((await main()).classList.contains("otd-follow-league")).toBe(true);
    expect(links()).toBeNull();
    cleanup();
    // A league practice can't copy has only its draft to open.
    open([league({ draftStart: NOW + 14 * DAY, teams: 20 })], 3);
    expect((await main()).classList.contains("otd-follow-league")).toBe(true);
    expect(links()).toBeNull();
  });

  it("says today for a draft later today", async () => {
    open([league({ draftStart: NOW + 3 * HOUR })], 3);
    await main();
    expect(figure()).toBe("Draft in 3 h 0 min");
    expect(screen.getByText(/^Starts today, 3:00 PM/)).toBeTruthy();
  });

  it("runs by the second near the start, without a screen reader reading each one", async () => {
    vi.useRealTimers();
    open([league({ draftStart: Date.now() + 9 * MINUTE })], 3);
    await main();
    const first = figure();
    expect(first).toMatch(/^(9:00|8:5\d)$/);
    await waitFor(() => expect(figure()).not.toBe(first), { timeout: 2500 });
    // A timer's live setting is off unless a page turns it on.
    expect(screen.getByRole("timer").hasAttribute("aria-live")).toBe(false);
  });

  it("never counts below nothing: a date that passed says when it was due", async () => {
    open([league({ draftStart: NOW - 5 * DAY })], 3);
    await main();
    expect(figure()).toBe("Not started yet");
    expect(screen.getByText(/^Was due Fri, Aug 20/)).toBeTruthy();
  });

  it("says so when there is no date and no order", async () => {
    open([league()], null);
    await main();
    expect(figure()).toBe("No date yet");
    expect(screen.getByText("The date shows here once it is set on Sleeper.")).toBeTruthy();
    expect(screen.getByText("Draft order not set yet")).toBeTruthy();
    expect(document.querySelector(".otd-order")).toBeNull();
  });

  it("draws the order while it fits a small phone, and says the spot in words above that", async () => {
    open([league({ teams: 14 })], 7);
    await main();
    expect(document.querySelectorAll('.otd-order [data-round="1"]')).toHaveLength(14);
    expect(document.querySelectorAll('.otd-order [data-yours="true"]')).toHaveLength(6);
    cleanup();
    open([league({ teams: 20 })], 7);
    await main();
    expect(document.querySelector(".otd-order")).toBeNull();
    expect(document.querySelector(".otd-spot")?.textContent).toBe("You pick 7th of 20");
  });

  it("gives an auction no spot and no board", async () => {
    const store = new Store();
    keptSetup(store, 3, { auction: true });
    open([league()], 3, { storage: store });
    await main();
    expect(screen.getByText("Auction draft")).toBeTruthy();
    expect(document.querySelector(".otd-order")).toBeNull();
  });

  it("lights the person's own picks, back and forth, and each round alike when linear", () => {
    expect([1, 2, 3].map((round) => pickNumber(12, false, round, 3))).toEqual([3, 22, 27]);
    expect([1, 2, 3].map((round) => pickNumber(12, true, round, 3))).toEqual([3, 15, 27]);
  });

  it("reads the date and spot when nothing is kept here, and not again when it is", async () => {
    const store = new Store();
    const day = (): Promise<DraftDay> =>
      Promise.resolve({
        setup: { ...DEFAULT_SETUP, teams: 10, slot: 7, source: { kind: "sleeper", id: MINE } },
        facts: { dateMs: NOW + 2 * DAY, readAt: NOW, drafted: false },
      });
    const loadDay = vi.fn(day);
    open([], 7, { storage: store, loadDay });
    await main();
    expect(figure()).toBe("Draft in 2 days");
    expect(loadDay).toHaveBeenCalledTimes(1);
    cleanup();
    loadDay.mockClear();
    open([league({ draftStart: NOW + 2 * DAY })], 3, { loadDay });
    await main();
    expect(loadDay).not.toHaveBeenCalled();
  });

  it("holds its place with one grey card while the league is read", async () => {
    let answer: (leagues: readonly SleeperUserLeague[]) => void = () => undefined;
    open([], 3, {
      loadLeagues: () =>
        new Promise((resolve) => {
          answer = (leagues) => resolve({ kind: "ok", leagues });
        }),
    });
    expect(document.querySelector(".otd-lobby .ots-skel")).not.toBeNull();
    await act(() => {
      answer([league({ draftStart: NOW + DAY })]);
      return Promise.resolve();
    });
    await main();
    expect(document.querySelector(".ots-skel")).toBeNull();
  });
});

describe("two leagues", () => {
  it("shows the one still to draft when the chosen one has drafted, with its own spot", async () => {
    const store = new Store();
    keptSetup(store, 3);
    const { followed } = open(
      [
        league({ status: "in_season" }),
        league({ leagueId: OTHER, name: "Office Pool", draftId: "900002", draftStart: NOW + DAY }),
      ],
      null,
      {
        storage: store,
        readLeague: (id) =>
          Promise.resolve(
            id === MINE
              ? { state: { kind: "drafted" }, name: "Sunday Lights", draftSlot: 3 }
              : { state: { kind: "pre-draft", draftId: "900002" }, name: "x", draftSlot: 11 },
          ),
      },
    );
    const button = await main();
    expect(screen.getByRole("heading", { name: "Office Pool" })).toBeTruthy();
    expect(document.querySelector(".otd-spot")?.textContent).toBe("You pick 11th of 12");
    // The Board is on the other league: nothing is counted for this one.
    expect(await screen.findByRole("link", { name: "Get ready for this draft" })).toBeTruthy();
    fireEvent.click(button);
    await waitFor(() => expect(followed).toEqual(["900002"]));
  });
});

describe("a page left open", () => {
  /** What Sleeper says now; the page's reads see each change. */
  function leftOpen(first: SleeperUserLeague, slot: number | null) {
    const says = { league: first, slot, fails: false };
    const reads = { list: 0 };
    open([], slot, {
      loadLeagues: () => {
        reads.list += 1;
        return Promise.resolve(
          says.fails ? { kind: "problem", message: "x" } : { kind: "ok", leagues: [says.league] },
        );
      },
      readLeague: () =>
        Promise.resolve(
          says.fails
            ? null
            : readState({
                status: says.league.status,
                draftId: says.league.draftId,
                draftType: "snake",
                draftSlot: says.slot,
              }),
        ),
    });
    return { says, reads };
  }
  const later = (ms: number): void => void vi.setSystemTime(Date.now() + ms);
  const lookAt = (): void =>
    void act(() => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
  const spot = (): string | null | undefined => document.querySelector(".otd-spot")?.textContent;

  it("says the draft is on once it has started, not that it hasn't", async () => {
    const { says } = leftOpen(league({ draftStart: NOW + HOUR }), 4);
    await main();
    says.league = league({ status: "drafting", draftStart: NOW + HOUR });
    later(HOUR + 12 * MINUTE);
    lookAt();
    await waitFor(() => expect(figure()).toBe("On now"));
  });

  it("shows the spot once the order is set, and never goes grey for it", async () => {
    const { says } = leftOpen(league({ draftStart: NOW + HOUR }), null);
    await main();
    expect(spot()).toBe("Draft order not set yet");
    says.slot = 7;
    later(5 * MINUTE);
    lookAt();
    expect(screen.getByRole("button", { name: "Open the draft" })).toBeTruthy();
    await waitFor(() => expect(spot()).toBe("You pick 7th of 12"));
  });

  it("keeps what it had when a later read fails, and doesn't read at every glance", async () => {
    const { says, reads } = leftOpen(league({ draftStart: NOW + HOUR }), 4);
    await main();
    const before = reads.list;
    lookAt();
    expect(reads.list).toBe(before);
    says.fails = true;
    later(5 * MINUTE);
    lookAt();
    await waitFor(() => expect(reads.list).toBe(before + 1));
    await act(() => Promise.resolve());
    expect(spot()).toBe("You pick 4th of 12");
  });
});

describe("what is left to do", () => {
  it("shows everything left, each leading to where it is done", async () => {
    const store = new Store();
    keptSetup(store, 3, { scoringChecked: false });
    rememberFacts(store, `sleeper:${MINE}`, {
      dateMs: null,
      readAt: NOW - 90 * DAY,
      drafted: false,
    });
    open([league({ draftStart: NOW + 3 * DAY })], 3, { storage: store });
    expect(await screen.findByRole("heading", { name: "4 things left to do" })).toBeTruthy();
    const card = document.querySelector(".otd-left") as HTMLElement;
    const hrefs = [...card.querySelectorAll(".otd-rows a")].map((a) => a.getAttribute("href"));
    expect(hrefs).toContain("/app/board/#set-scoring");
    expect(hrefs).toContain("/app/board/#set-fill");
    expect(hrefs).toContain("/app/cheatsheet/");
    expect(screen.queryByRole("link", { name: "The whole list" })).toBeNull();
  });

  it("does not say the order isn't set under a card that names the spot", async () => {
    const words = /hasn't set the draft order/;
    const store = new Store();
    keptSetup(store, 0);
    open([league({ draftStart: NOW + 3 * DAY })], 4, { storage: store });
    expect(await screen.findByRole("heading", { name: /things? left to do/ })).toBeTruthy();
    expect(document.querySelector(".otd-spot")?.textContent).toBe("You pick 4th of 12");
    expect(screen.queryByText(words)).toBeNull();
    cleanup();
    open([league({ draftStart: NOW + 3 * DAY })], null, { storage: store });
    expect(await screen.findByText(words)).toBeTruthy();
  });

  it("names what to do, not how things stand", async () => {
    open([league({ draftStart: NOW + 3 * DAY })], 3);
    await screen.findByRole("heading", { name: /left to do/ });
    const rows = within(document.querySelector(".otd-left") as HTMLElement);
    const practice = rows.getByRole("link", { name: "Practice this draft" });
    expect(practice.getAttribute("href")).toBe("/app/practice/");
    const sheet = screen.getByRole("link", { name: "Print your cheat sheet" });
    expect(sheet.getAttribute("href")).toBe("/app/cheatsheet/");
    expect(screen.queryByText("See all")).toBeNull();
  });
});

describe("the link box", () => {
  it("is open for a link brought back from the sign-in", async () => {
    open([league({ draftStart: NOW + 3 * DAY })], 3, { pasteFromAddress: OTHER });
    await main();
    expect(fold().open).toBe(true);
  });

  it("is in the same fold after the draft", async () => {
    open([league({ status: "in_season" })], 3, {
      readLeague: () =>
        Promise.resolve({ state: { kind: "drafted" }, name: "Sunday Lights", draftSlot: 3 }),
    });
    await screen.findByText("Your draft is done");
    expect(screen.getByRole("heading", { name: "Sunday Lights" }).tagName).toBe("H2");
    expect(screen.getByRole("link", { name: "See your week" })).toBeTruthy();
    expect(fold().open).toBe(false);
    expect(screen.queryByRole("timer")).toBeNull();
  });
});

it("uses the whole width on a laptop: two columns, the card across both", () => {
  const wide = LOBBY_CSS.slice(LOBBY_CSS.lastIndexOf("@media (min-width: 900px)"));
  expect(wide).toMatch(/\.otd-setup\.otd-lobby \{ display: grid; max-width: none; grid-template/);
});

it("leaves the page as it was with no league chosen", async () => {
  open([], null, { storage: new Store(), leagueId: null, leagueUser: null });
  await screen.findByRole("button", { name: "Follow the draft" });
  expect(document.querySelector(".otd-lobby")).toBeNull();
  expect(fold()).toBeNull();
});

describe("a league brought back from signing in", () => {
  it("opens the folded link box, so its number is seen", async () => {
    open([league({})], 3, { pasteFromAddress: MINE });
    await main();
    await waitFor(() => expect(document.querySelector("details.otd-other[open]")).not.toBeNull());
  });
});
