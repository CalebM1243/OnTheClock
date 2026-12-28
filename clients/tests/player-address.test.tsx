/** A player's page has its own address (issue #2002): Back closes it, a reload or a sent
 * link opens it again, and Previous and Next walk the list he was opened from. */
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { PlayerView } from "../src/core/api.gen";
import { parseDeepLink } from "../src/league/deep-link";
import type { LeagueFetch, Platform } from "../src/league/load";
import { browserTabHistory, type HistoryPage } from "../src/league/tab-history";
import { playerHash, takePlayerWish, wishPlayer } from "../src/player/address";
import { PlayerOpener, Tap } from "../src/player/Tap";

const KEPT: Record<string, string> = {
  "ontheclock.league.v1": JSON.stringify({ leagueId: "1180208371531350016", username: "me" }),
  "ontheclock.league.espn.v1": "252353",
};
/** A league of each site, already chosen. */
const CHOSEN = { getItem: (key: string) => KEPT[key] ?? null };
const man = (n: number) => ({
  playerId: String(n),
  name: `Man ${n}`,
  position: "RB",
  team: "DET",
  injury: null,
});
const view = (id: string): PlayerView => ({
  opponents: {},
  playerId: id,
  status: "yours",
  owner: "My Team",
  ahead: null,
  restPoints: null,
  restWeeks: 0,
  closed: null,
  bodyPart: null,
  byeWeek: null,
  matchup: null,
  games: [],
  season: null,
  who: { name: `Man ${id}`, position: "RB", team: "DET" },
});

/** The server: any player asked for, except 404, which the league doesn't have. */
const server = () =>
  vi.fn<LeagueFetch>((url) => {
    const id = /\/players\/([^?]+)/.exec(url)?.[1] ?? "";
    const status = id === "404" ? 404 : 200;
    return Promise.resolve({ status, json: () => Promise.resolve(view(id)) });
  });

/** A browser's history: entries with a state and an address, and Back and Forward. */
function browser(state: unknown = null, url = "/app/league/") {
  const entries = [{ state, url }];
  let at = 0;
  const heard = new Set<Parameters<HistoryPage["addEventListener"]>[1]>();
  const go = (by: number) => {
    at += by;
    for (const on of [...heard]) on({ state: entries[at]!.state });
  };
  const page: HistoryPage = {
    history: {
      get state() {
        return entries[at]!.state;
      },
      pushState: (next, _, to) => {
        entries.splice(++at, entries.length, { state: next, url: to ?? entries[at - 1]!.url });
      },
      replaceState: (next, _, to) => {
        entries[at] = { state: next, url: to ?? entries[at]!.url };
      },
      back: () => queueMicrotask(() => go(-1)),
    },
    addEventListener: (_, on) => void heard.add(on),
    removeEventListener: (_, on) => void heard.delete(on),
  };
  return { page, entries, at: () => at, url: () => entries[at]!.url, go };
}

function league(world = browser(), ids = [1, 2, 3], platform: Platform = "sleeper") {
  const fetch = server();
  const drawn = (list: number[]) => (
    <PlayerOpener
      serverUrl="https://x.test"
      storage={CHOSEN}
      fetch={fetch}
      token="k"
      platform={platform}
      view="waivers"
      tabHistory={browserTabHistory(world.page)}
      onOpenTab={vi.fn()}
    >
      <ol>
        {list.map((n) => (
          <li key={n}>
            <Tap player={man(n)} />
          </li>
        ))}
      </ol>
    </PlayerOpener>
  );
  const { rerender } = render(drawn(ids));
  return { fetch, world, redraw: (list: number[]) => rerender(drawn(list)) };
}

const tap = (n: number) =>
  fireEvent.click(screen.getByRole("button", { name: `Man ${n}, player details` }));
const sheetOf = (n: number) => screen.findByRole("dialog", { name: `Man ${n}` });
const button = (name: string) => screen.getByRole("button", { name });
/** The browser's own Back. */
const back = (world: ReturnType<typeof browser>) =>
  act(() => {
    world.go(-1);
    return Promise.resolve();
  });
const gone = () => waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());

/** Takes the page down, listeners and all, before anything else is asked for. */
const leave = () =>
  act(() => {
    cleanup();
    return Promise.resolve();
  });

afterEach(async () => {
  await leave();
  takePlayerWish();
});

describe("the address", () => {
  it("is put behind the tab's when he opens, and Back closes him", async () => {
    const { world } = league();
    tap(2);
    await sheetOf(2);
    expect(world.url()).toBe(`${location.pathname}#waivers/p/2`);
    await back(world);
    await gone();
    expect(world.url()).toBe("/app/league/");
  });

  it("is taken up again after a reload, with no second entry", async () => {
    const world = browser();
    league(world);
    tap(2);
    await sheetOf(2);
    await leave(); // the page goes, its history stays
    wishPlayer("2");
    league(world);
    await sheetOf(2);
    expect(world.entries).toHaveLength(2);
    await back(world);
    await gone();
  });

  it("opens a sent link on him, named by the answer, over the page it can go back to", async () => {
    wishPlayer("7");
    const { world } = league();
    await sheetOf(7);
    expect(world.entries).toHaveLength(2);
    fireEvent.click(button("Close"));
    await gone();
    expect(world.at()).toBe(0);
  });

  it("says so for a player this league doesn't have, never another league's", async () => {
    wishPlayer("404");
    const { fetch } = league(browser(), [1], "espn");
    expect(await screen.findByText("This league's numbers don't have him.")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Player" })).toBeTruthy();
    expect(fetch.mock.calls.every(([url]) => !url.includes("sleeper"))).toBe(true);
  });

  it("is read from a link, for both sites' numbers, and nothing else", () => {
    const tab = (hash: string) => parseDeepLink(hash);
    expect(tab("#waivers/p/4866")).toMatchObject({ tab: "waivers", player: "4866" });
    expect(tab(playerHash("lineup", "-16034"))).toMatchObject({ player: "-16034" });
    expect(tab("#waivers/p/a%20b")?.player).toBeUndefined();
    expect(tab("#waivers/p/4866/more")?.player).toBeUndefined();
    expect(tab("#nothing/p/4866")).toBeNull();
  });
});

describe("Previous and Next", () => {
  it("walk the list in its order, off at the ends, in one history entry", async () => {
    const { world } = league();
    tap(1);
    await sheetOf(1);
    expect(screen.getByText("1 of 3")).toBeTruthy();
    expect(button("Previous").getAttribute("aria-disabled")).toBe("true");
    button("Next").focus();
    fireEvent.click(button("Next"));
    await sheetOf(2);
    expect(document.activeElement).toBe(button("Next"));
    fireEvent.click(button("Next"));
    await sheetOf(3);
    expect(button("Next").getAttribute("aria-disabled")).toBe("true");
    fireEvent.click(button("Next"));
    expect(screen.getByText("3 of 3")).toBeTruthy();
    expect(world.entries).toHaveLength(2);
    expect(world.url()).toContain("#waivers/p/3");
    await back(world);
    await gone();
  });

  it("take the left and right arrow keys", async () => {
    league();
    tap(2);
    const sheet = await sheetOf(2);
    fireEvent.keyDown(sheet, { key: "ArrowRight" });
    await sheetOf(3);
    fireEvent.keyDown(sheet, { key: "ArrowLeft" });
    await sheetOf(2);
  });

  it("give the focus back to the row of the player now shown", async () => {
    league();
    const row = () => screen.getByRole("button", { name: "Man 2, player details" });
    row().getBoundingClientRect = () => ({ top: 10, bottom: 50 }) as DOMRect;
    tap(1);
    await sheetOf(1);
    fireEvent.click(button("Next"));
    await sheetOf(2);
    fireEvent.click(button("Close"));
    await gone();
    expect(document.activeElement).toBe(row());
  });

  it("keep the list as it was tapped while the page under changes", async () => {
    const { redraw } = league();
    tap(1);
    await sheetOf(1);
    redraw([9, 1]);
    fireEvent.click(button("Next"));
    await sheetOf(2);
    expect(screen.getByText("2 of 3")).toBeTruthy();
  });

  it("make no more than one read a step and show the last one asked for", async () => {
    const ids = Array.from({ length: 11 }, (_, i) => i + 1);
    const { fetch } = league(browser(), ids);
    tap(1);
    await sheetOf(1);
    for (let step = 0; step < 10; step++) fireEvent.click(button("Next"));
    await sheetOf(11);
    await act(() => Promise.resolve());
    expect(
      fetch.mock.calls.filter(([url]) => url.includes("/players/")).length,
    ).toBeLessThanOrEqual(11);
    expect(screen.getByRole("heading", { name: "Man 11" })).toBeTruthy();
  });

  it("are not shown for a list of one", async () => {
    league(browser(), [1]);
    tap(1);
    await sheetOf(1);
    expect(screen.queryByRole("button", { name: "Next" })).toBeNull();
  });
});
