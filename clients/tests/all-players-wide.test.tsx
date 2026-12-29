/** "All players" as one wide table (issue #2949): what is asked for, its columns, and how a
 * heading sorts both ways. A made-up league. */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { PlayerListOut, PlayerRowOut } from "../src/core/api.gen";
import { forgetChoices, playersTab } from "../src/league/AllPlayers";
import type { LeagueFetch } from "../src/league/load";
import type { TabProps } from "../src/league/types";

beforeEach(() => {
  vi.stubGlobal("matchMedia", () => ({
    matches: true,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
});

afterEach(() => {
  cleanup();
  forgetChoices();
  vi.unstubAllGlobals();
});

const row = (name: string, over: Partial<PlayerRowOut> = {}): PlayerRowOut => ({
  playerId: name,
  name,
  position: "RB",
  team: "PIT",
  injury: null,
  status: "free",
  owner: null,
  addable: "now",
  games: 4,
  points: 41.5,
  perGame: 10.4,
  last: 12.5,
  owned: 62,
  started: 30,
  change: 4,
  expected: 9.1,
  bye: 7,
  meets: { opponent: "BAL", home: false },
  use: {
    snaps: 71,
    touches: 80,
    targets: 12,
    carries: 68,
    nearGoal: 5,
    catches: 9,
    yards: 410,
    touchdowns: 3,
    passes: null,
    passYards: null,
    passTouchdowns: null,
    interceptions: null,
  },
  ...over,
});

const answer = (over: Partial<PlayerListOut> = {}): PlayerListOut => ({
  week: 9,
  weeks: 8,
  firstWeek: 5,
  scored: true,
  page: 1,
  total: 1,
  more: false,
  hidden: 0,
  players: [row("Ada Able")],
  ...over,
});

function page(body: PlayerListOut) {
  const asked: string[] = [];
  const fetch = ((url: string) => {
    asked.push(new URL(url).search);
    return Promise.resolve({ status: 200, json: () => Promise.resolve(body) });
  }) as unknown as LeagueFetch;
  const stored: Record<string, string> = {
    "ontheclock.league.v1": JSON.stringify({
      leagueId: "900000000000000001",
      name: "Made Up",
      username: "me",
    }),
  };
  const props = {
    fetch,
    serverUrl: "https://s",
    token: "t",
    platform: "sleeper",
    storage: { getItem: (k: string) => stored[k] ?? null, setItem: () => undefined },
    now: () => 0,
    onKey: () => undefined,
  } as unknown as TabProps;
  const Panel = () => playersTab.panel(props);
  render(<Panel />);
  return asked;
}

const last = (asked: readonly string[]) => asked[asked.length - 1];
const headings = () =>
  screen.getAllByRole("columnheader").map((h) => h.querySelector("button")?.textContent ?? "");
const sort = (name: RegExp) => fireEvent.click(screen.getByRole("button", { name }));
const sorted = () => document.querySelector("th[aria-sort]")?.getAttribute("aria-sort");

describe("All players on a wide screen", () => {
  it("asks for points and use at once, and has no view to choose", async () => {
    const asked = page(answer());
    await screen.findByRole("table");
    expect(last(asked)).toBe("?user=me&over=4&sort=points&show=all&page=1");
    expect(screen.queryByRole("combobox", { name: "Show" })).toBeNull();
  });

  it("puts every figure in a row, under its group", async () => {
    page(answer());
    const table = await screen.findByRole("table");
    for (const group of ["This week", "So far", "Use", "On Sleeper"])
      expect(within(table).getByRole("columnheader", { name: group })).toBeTruthy();
    const figures = [...table.querySelectorAll("tbody td")].map((c) =>
      (c.textContent ?? "").replace(/\s+/g, " "),
    );
    expect(figures.length).toBeGreaterThanOrEqual(10);
    expect(figures).toContain("62%");
    expect(figures).toContain("+4%");
    expect(figures).toContain("410");
  });

  it("leaves out a column that no row has, and marks what one row lacks with a dash", async () => {
    const { owned: _o, started: _s, change: _c, ...bare } = row("Bo Bare");
    page(answer({ players: [row("Ada Able"), bare] }));
    const table = await screen.findByRole("table");
    expect(headings()).toContain("OwnOwned on Sleeper");
    const rows = table.querySelectorAll("tbody tr");
    expect(rows[1]?.textContent).toContain("–");
    cleanup();
    forgetChoices();
    page(answer({ players: [bare] }));
    await screen.findByRole("table");
    expect(screen.queryByRole("columnheader", { name: "On Sleeper" })).toBeNull();
  });

  it("turns a column round at a second press", async () => {
    const asked = page(answer());
    await screen.findByRole("table");
    sort(/Owned on Sleeper/);
    await waitFor(() => expect(last(asked)).toContain("sort=owned"));
    expect(last(asked)).not.toContain("reverse");
    expect(sorted()).toBe("descending");
    sort(/Owned on Sleeper/);
    await waitFor(() => expect(last(asked)).toContain("reverse=true"));
    expect(sorted()).toBe("ascending");
    expect(document.querySelector("caption")?.textContent).toBe(
      "All players, sorted by Owned on Sleeper, smallest first",
    );
  });

  it("starts an opponent or a bye from the smallest", async () => {
    const asked = page(answer());
    await screen.findByRole("table");
    sort(/Bye/);
    await waitFor(() => expect(last(asked)).toContain("sort=bye"));
    expect(sorted()).toBe("ascending");
    sort(/Opponent/);
    await waitFor(() => expect(last(asked)).toContain("sort=opponent"));
    expect(document.querySelector("caption")?.textContent).toContain("from A");
  });

  it("has no week ahead once the season is over", async () => {
    page(answer({ over: "This season is over." }));
    await screen.findByRole("table");
    for (const group of ["This week", "On Sleeper"])
      expect(screen.queryByRole("columnheader", { name: group })).toBeNull();
    expect(screen.queryByRole("button", { name: /Bye/ })).toBeNull();
  });
});
