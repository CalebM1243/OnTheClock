/** The Draft page on draft night (#1314): the draft that is next is offered first. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { SleeperUserLeague } from "../src/core/api.gen";
import { App, type AppProps } from "../src/dashboard/app";
import { draftWhen, nextDrafts } from "../src/dashboard/next-drafts";
import type { TextStore } from "../src/dashboard/remembered";
import { parseDeepLink } from "../src/league/deep-link";
import { readState } from "../src/league/draft-state";
import { ESPN_CHOICE_KEY, savePlatform } from "../src/league/load";
import { DEFAULT_SETUP, saveSetup } from "../src/site/league-setup";
import { loadReady, rememberFacts } from "../src/site/ready";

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
    status: "pre_draft",
    draftId: leagueId === SOON ? "900001" : "900002",
    draftStart: Date.now() + (leagueId === SOON ? DAY : 8 * DAY),
    season: "2028",
    previousLeagueId: null,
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

const followNames = (): string[] =>
  screen.getAllByRole("button", { name: /Follow .*'s draft/ }).map((b) => b.textContent ?? "");

describe("the Draft page with two leagues", () => {
  it("offers the sooner draft first, not the league opened last", async () => {
    open([league(LATER), league(SOON)]);
    await screen.findByRole("button", { name: /Follow Family League's draft/ });
    expect(followNames()[0]).toMatch(/Family League/);
    expect(followNames()).toHaveLength(2);
    expect(screen.getByText(/Get ready for Family League's draft/)).toBeTruthy();
  });

  it("puts a draft that is on now first and leaves a drafted league out", async () => {
    open([
      league(SOON),
      league(LATER, { status: "drafting" }),
      league("1180000000000000003", { status: "in_season", name: "Done League" }),
    ]);
    await screen.findByRole("button", { name: /Office League.*On now/ });
    expect(followNames()[0]).toMatch(/Office League/);
    expect(screen.queryByRole("button", { name: /Done League/ })).toBeNull();
  });

  it("looks the person's seat up in the league that was followed", async () => {
    const { read } = open([league(SOON), league(LATER)]);
    fireEvent.click(await screen.findByRole("button", { name: /Follow Family League/ }));
    await waitFor(() => expect(read).toHaveBeenCalledWith(SOON, TOKEN, "me"));
  });

  it.each([
    ["no username", { leagueUser: null }],
    ["no way to list", { loadLeagues: undefined }],
  ])("keeps the chosen league's button with %s", async (_, props) => {
    open([league(SOON)], props as Partial<AppProps>);
    await screen.findByRole("button", { name: "Follow Office League's draft" });
    expect(screen.queryByRole("button", { name: /Family/ })).toBeNull();
  });

  it("keeps the chosen league's button when the list can't be read", async () => {
    open(null);
    await screen.findByRole("button", { name: "Follow Office League's draft" });
  });
});

describe("which drafts are next", () => {
  const now = Date.UTC(2027, 7, 29, 17);

  it("sorts on now, then by date, then undated, and stops at three", () => {
    const found = nextDrafts(
      [
        league("1", { draftStart: null }),
        league("2", { draftStart: now + 2 * DAY }),
        league("3", { draftStart: now + DAY }),
        league("4", { status: "drafting" }),
        league("5", { status: "complete" }),
        league("6", { draftId: null }),
      ],
      now,
    );
    expect(found.map((d) => d.leagueId)).toEqual(["4", "3", "2"]);
  });

  it("treats a date long past on an unstarted draft as no date", () => {
    const [only] = nextDrafts([league("1", { draftStart: now - 3 * DAY })], now);
    expect(only?.start).toBeNull();
  });

  it("says when in the reader's time zone", () => {
    const at = (start: number | null, onNow = false) =>
      draftWhen({ leagueId: "1", draftId: "2", name: "x", onNow, start }, now, "America/Chicago");
    expect(at(now + 6 * 3_600_000)).toBe("Today, 6:00 PM");
    expect(at(now + 7 * DAY + 6 * 3_600_000)).toBe("Sun, Sep 5, 6:00 PM");
    expect(at(null)).toBe("No date yet");
    expect(at(null, true)).toBe("On now");
  });
});

describe("the Draft page after the draft (#1315)", () => {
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
    expect(screen.queryByRole("button", { name: /Follow .*'s draft/ })).toBeNull();
    await waitFor(() => expect(box().value).toBe(""));
    await waitFor(() => expect(loadReady(store).facts[`sleeper:${LATER}`]?.drafted).toBe(true));
  });

  it.each(["pre_draft", "drafting"])(
    "doesn't call a %s keeper league's draft done, and keeps the line",
    async (status) => {
      const read = readState({ status, hasPlayers: true, draftId: "900002", name: "Office" });
      const store = after({ readLeague: () => Promise.resolve(read) });
      await screen.findByText(/Get ready/, { selector: ".ots-ready-line a" });
      expect(screen.queryByText("Your draft is done")).toBeNull();
      expect(loadReady(store).facts[`sleeper:${LATER}`]?.drafted).toBe(false);
    },
  );

  it("offers no Sleeper season to someone now on ESPN", async () => {
    const store = new Store();
    savePlatform(store, "espn");
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    open([league("1", { status: "in_season", previousLeagueId: LATER })], {
      storage: store,
      readLeague: () =>
        Promise.resolve({ state: { kind: "over" }, name: "Office League", draftSlot: null }),
    });
    await new Promise((r) => setTimeout(r, 30));
    expect(screen.queryByRole("button", { name: "Go to this year's league" })).toBeNull();
  });

  it("leads to the recap when the season is over", async () => {
    after(drafted("over"));
    const recap = await screen.findByRole("link", { name: "See the season recap" });
    expect(recap.getAttribute("href")).toBe("/app/league/#recap");
    expect(screen.getByText("This season is over")).toBeTruthy();
  });

  it("puts another league's draft that is still to come first", async () => {
    after(drafted("drafted"), [league(SOON), league(LATER, { status: "in_season" })]);
    await screen.findByRole("button", { name: /Follow Family League's draft/ });
    expect(screen.queryByText("Your draft is done")).toBeNull();
  });

  it.each([
    ["drafted", { drafted: true, seasonOver: false }, "See your week"],
    ["over", { drafted: true, seasonOver: true }, "See the season recap"],
  ])("does the same for an ESPN league that is %s", async (_, state, link) => {
    const store = new Store();
    savePlatform(store, "espn");
    store.setItem(ESPN_CHOICE_KEY, "4242");
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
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
    await waitFor(() => expect(loadReady(store).facts["espn:4242"]?.drafted).toBe(true));
  });

  it("is read by the League page's address too", () => {
    expect(parseDeepLink("#recap")?.tab).toBe("recap");
  });
});
