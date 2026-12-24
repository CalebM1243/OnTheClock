/** The Draft page on draft night (#1314): the draft that is next is offered first. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { SleeperUserLeague } from "../src/core/api.gen";
import { App, type AppProps } from "../src/dashboard/app";
import { draftWhen, nextDrafts } from "../src/dashboard/next-drafts";
import type { TextStore } from "../src/dashboard/remembered";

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
