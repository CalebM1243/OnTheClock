/** The Draft page on draft night (#1314): the draft that is next is offered first. */
import { keepEspnLeagues } from "../src/site/espn-names";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { SleeperUserLeague } from "../src/core/api.gen";
import { draftWhen, nextDrafts } from "../src/dashboard/next-drafts";
import { App, type AppProps } from "../src/dashboard/app";
import type { TextStore } from "../src/dashboard/remembered";
import { readState } from "../src/league/draft-state";
import { rememberDrafted } from "../src/league/drafted-leagues";
import { ESPN_CHOICE_KEY, savePlatform } from "../src/league/load";
import { DEFAULT_SETUP, saveSetup } from "../src/site/league-setup";
import { loadReady, rememberFacts } from "../src/site/ready";
import { leagueOver } from "../src/league/over-leagues";

afterEach(cleanup);

const DAY = 86_400_000;
const TOKEN = "league-token-0123456789";
const SOON = "1180000000000000001";
const LATER = "1180000000000000002";

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

function league(leagueId: string, extra: Partial<SleeperUserLeague> = {}): SleeperUserLeague {
  return {
    leagueId,
    name: leagueId === SOON ? "Family League" : "Office League",
    teams: 12,
    guillotine: false,
    formatName: "",
    status: "pre_draft",
    draftId: leagueId === SOON ? "900001" : "900002",
    draftStart: Date.now() + (leagueId === SOON ? DAY : 8 * DAY),
    season: "2028",
    previousLeagueId: null,
    lastSeason: false,
    ...extra,
  };
}

/** The page as someone who last opened the league that drafts later. */
function open(leagues: readonly SleeperUserLeague[] | null, props: Partial<AppProps> = {}) {
  const store = new Store();
  store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
  const read = vi.fn<NonNullable<AppProps["readLeague"]>>(() =>
    Promise.resolve({
      state: { kind: "pre-draft", draftId: "900002" },
      name: "Office League",
      draftSlot: 3,
    }),
  );
  render(
    <App
      serverUrl="https://draft.example"
      storage={store}
      leagueId={LATER}
      leagueUser="me"
      readLeague={read}
      loadLeagues={() =>
        Promise.resolve(
          leagues === null ? { kind: "problem", message: "down" } : { kind: "ok", leagues },
        )
      }
      createClient={() => ({
        start: () => undefined,
        retry: () => undefined,
        stop: () => undefined,
        online: () => undefined,
        offline: () => undefined,
      })}
      {...props}
    />,
  );
  return { store, read };
}

const openIt = () => screen.findByRole("button", { name: "Open the draft" });

describe("the Draft page with two leagues", () => {
  it("offers the sooner draft first, not the league opened last", async () => {
    open([league(LATER), league(SOON)]);
    await openIt();
    expect(screen.getByRole("heading", { name: "Family League" })).toBeTruthy();
    expect(screen.getByRole("button", { name: /^Office League/ })).toBeTruthy();
    expect(await screen.findByRole("link", { name: "Get ready for this draft" })).toBeTruthy();
  });

  it("puts a draft that is on now first and leaves a drafted league out", async () => {
    open([
      league(SOON),
      league(LATER, { status: "drafting" }),
      league("1180000000000000003", { status: "in_season", name: "Done League" }),
    ]);
    await openIt();
    expect(screen.getByRole("heading", { name: "Office League" })).toBeTruthy();
    expect(screen.getByRole("timer").textContent).toBe("On now");
    expect(screen.getByRole("button", { name: /^Family League/ })).toBeTruthy();
    expect(screen.queryByText(/Done League/)).toBeNull();
  });

  it("looks the person's seat up in the league that was followed", async () => {
    const { read } = open([league(SOON), league(LATER)]);
    fireEvent.click(await openIt());
    await waitFor(() => expect(read).toHaveBeenCalledWith(SOON, TOKEN, "me"));
  });

  it.each([
    ["no username", { leagueUser: null }],
    ["no way to list", { loadLeagues: undefined }],
  ])("keeps the chosen league's button with %s", async (_, props) => {
    open([league(SOON)], props as Partial<AppProps>);
    await openIt();
    expect(screen.getByRole("heading", { name: "Office League" })).toBeTruthy();
    expect(screen.queryByText(/Family/)).toBeNull();
  });

  it("draws no card for one league while the list may name another (#1642)", async () => {
    const store = new Store();
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    rememberDrafted(store, LATER);
    let answer: (got: { kind: "ok"; leagues: SleeperUserLeague[] }) => void = () => undefined;
    open([], {
      storage: store,
      loadLeagues: () =>
        new Promise((done) => {
          answer = done;
        }),
    });
    await act(() => new Promise((r) => setTimeout(r, 30)));
    expect(screen.queryByText("Your draft is done")).toBeNull();
    await act(() => Promise.resolve().then(() => answer({ kind: "ok", leagues: [league(SOON)] })));
    await openIt();
    expect(screen.getByRole("heading", { name: "Family League" })).toBeTruthy();
  });

  it("keeps the chosen league's button when the list can't be read", async () => {
    open(null);
    await openIt();
    expect(screen.getByRole("heading", { name: "Office League" })).toBeTruthy();
  });
});

describe("the Draft page after the draft (#1315)", () => {
  afterEach(() => void vi.useRealTimers());
  const drafted = (kind: "drafted" | "over"): Partial<AppProps> => ({
    readLeague: () =>
      Promise.resolve({
        state: { kind },
        name: "Office League",
        draftSlot: null,
        draftedId: "900002",
      }),
  });

  /** The page with what the Board kept before the draft, and the draft's number. */
  function after(props: Partial<AppProps>, leagues: readonly SleeperUserLeague[] = []) {
    const store = new Store();
    store.setItem(
      "ontheclock.dashboard.v1",
      JSON.stringify({ token: TOKEN, draftId: "900002", slots: {} }),
    );
    saveSetup(store, { ...DEFAULT_SETUP, source: { kind: "sleeper", id: LATER } });
    rememberFacts(store, `sleeper:${LATER}`, {
      dateMs: null,
      readAt: Date.now() - DAY,
      drafted: false,
    });
    open(leagues, { storage: store, ...props });
    return store;
  }

  const box = (): HTMLInputElement =>
    screen.getByLabelText("Draft link or number", { selector: "input" });

  it("says the draft is done, leads to the week and counts down to nothing", async () => {
    const store = after(drafted("drafted"));
    const week = await screen.findByRole("link", { name: "See your week" });
    expect(week.getAttribute("href")).toBe("/app/league/");
    expect(screen.getByText("Your draft is done")).toBeTruthy();
    expect(screen.queryByText(/Get ready:|Get ready for your/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Open the draft" })).toBeNull();
    await waitFor(() => expect(box().value).toBe(""));
    await waitFor(() => expect(loadReady(store).facts[`sleeper:${LATER}`]?.drafted).toBe(true));
  });

  it.each(["pre_draft", "drafting"])(
    "doesn't call a %s keeper league's draft done, and offers it",
    async (status) => {
      const read = readState({
        status,
        draftStatus: status,
        hasPlayers: true,
        draftId: "900002",
        name: "Office",
      });
      const store = after({ readLeague: () => Promise.resolve(read) });
      await openIt();
      expect(screen.queryByText("Your draft is done")).toBeNull();
      expect(loadReady(store).facts[`sleeper:${LATER}`]?.drafted).toBe(false);
    },
  );

  it("offers no Sleeper season to someone now on ESPN", async () => {
    const store = new Store();
    savePlatform(store, "espn");
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    open([league("1", { status: "in_season", ...({ previousLeagueId: LATER } as object) })], {
      storage: store,
      readLeague: () =>
        Promise.resolve({ state: { kind: "over" }, name: "Office League", draftSlot: null }),
    });
    await new Promise((r) => setTimeout(r, 30));
    expect(screen.queryByRole("button", { name: "Go to this year's league" })).toBeNull();
  });

  it("says once that this year's draft is the next one (#1553)", async () => {
    open([league(SOON, { previousLeagueId: LATER })], {
      readLeague: () =>
        Promise.resolve({ state: { kind: "over" }, name: "Office League", draftSlot: null }),
    });
    await screen.findByRole("button", { name: "Go to this year's league" });
    expect(screen.queryByText(/has a new season/)).toBeNull();
    expect(screen.getByRole("heading", { name: "Family League" })).toBeTruthy();
  });

  it("leads to the recap when the season is over", async () => {
    after(drafted("over"));
    const recap = await screen.findByRole("link", { name: "See the season recap" });
    expect(recap.getAttribute("href")).toBe("/app/league/#recap");
    expect(screen.getByText("This season is over")).toBeTruthy();
    // No week to speak of, and the draft prep pages are told too (#3006).
    expect(screen.getByRole("link", { name: "Your league" })).toBeTruthy();
  });

  it("puts another league's draft that is still to come first", async () => {
    after(drafted("drafted"), [league(SOON), league(LATER, { status: "in_season" })]);
    await openIt();
    expect(screen.getByRole("heading", { name: "Family League" })).toBeTruthy();
    expect(screen.queryByText("Your draft is done")).toBeNull();
  });

  it.each([
    ["drafted", { drafted: true, seasonOver: false }, "See your week"],
    ["over", { drafted: true, seasonOver: true }, "See the season recap"],
  ])("does the same for an ESPN league that is %s", async (_, state, link) => {
    // With the 2027 season under way: before its first week, the card leads to the new team.
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2027-10-13T17:00:00Z"));
    const store = new Store();
    savePlatform(store, "espn");
    store.setItem(ESPN_CHOICE_KEY, "4242");
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    keepEspnLeagues(store, [{ id: "4242", name: "Kept League" }]);
    open([], {
      storage: store,
      leagueId: null,
      leagueUser: null,
      loadEspn: () =>
        Promise.resolve({
          kind: "ok",
          leagues: [{ leagueId: "4242", season: 2027, readAt: "", ...state } as never],
        }),
    });
    await screen.findByRole("link", { name: link });
    expect(screen.getAllByText(/Kept League/).length).toBeGreaterThan(0); // the server had no name
    await waitFor(() => expect(loadReady(store).facts["espn:4242"]?.drafted).toBe(true));
    expect(leagueOver({ storage: store, platform: "espn" }, "4242")).toBe(state.seasonOver);
  });
});

describe("what the card says without a date from the list", () => {
  it("says nothing of a date when the server says nothing of one", () => {
    const listed = { ...league("1"), draftStart: undefined } as object as Record<string, unknown>;
    delete listed["draftStart"];
    const [next] = nextDrafts([listed as object as SleeperUserLeague], 0);
    expect(next?.due).toBeUndefined();
    expect(next && draftWhen(next, 0)).toBe("");
  });
});

describe("the road to the draft on the Draft page (#2706)", () => {
  afterEach(() => void vi.useRealTimers());
  const road = () => screen.queryByRole("heading", { name: "Road to the draft" });
  const inJune = (): void => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2027-06-10T17:00:00Z"));
  };

  it("is there when no draft has a date", async () => {
    inJune();
    open([league(SOON, { draftStart: null }), league(LATER, { draftStart: null })]);
    await openIt();
    expect(await screen.findByRole("heading", { name: "Road to the draft" })).toBeTruthy();
  });

  it("is there with no league at all", async () => {
    inJune();
    open([], { leagueId: null, leagueUser: null });
    expect(await screen.findByRole("heading", { name: "Road to the draft" })).toBeTruthy();
  });

  it("goes once a draft has a date, under its countdown", async () => {
    inJune();
    open([league(SOON)]);
    await openIt();
    await act(() => new Promise((r) => setTimeout(r, 50)));
    expect(road()).toBeNull();
  });
});
