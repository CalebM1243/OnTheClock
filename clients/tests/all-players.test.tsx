/** "All players" (issue #2008): what is asked for, what each answer shows, and the ways in
 * and out. A made-up league. */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { PlayerListOut, PlayerRowOut } from "../src/core/api.gen";
import { forgetChoices, holder, playersTab } from "../src/league/AllPlayers";
import type { LeagueFetch } from "../src/league/load";
import { listPath } from "../src/league/players-load";
import { besideOf } from "../src/league/thumb";
import type { TabProps } from "../src/league/types";

afterEach(() => {
  cleanup();
  forgetChoices();
  vi.unstubAllGlobals();
});

const row = (name: string, over: Partial<PlayerRowOut> = {}): PlayerRowOut => ({
  playerId: name,
  name,
  position: "TE",
  team: "PIT",
  injury: null,
  status: "free",
  owner: null,
  addable: "now",
  games: 4,
  points: 41.5,
  perGame: 10.4,
  expected: 9.1,
  bye: 7,
  use: null,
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

type Answers = (url: URL) => { status: number; body: unknown };

function page(answers: Answers, over: Partial<TabProps> = {}) {
  const asked: string[] = [];
  const fetch = ((url: string) => {
    asked.push(url);
    const { status, body } = answers(new URL(url));
    return Promise.resolve({ status, json: () => Promise.resolve(body) });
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
    ...over,
  } as unknown as TabProps;
  const Panel = () => playersTab.panel(props);
  return { view: render(<Panel />), asked };
}

const ok =
  (over: Partial<PlayerListOut> = {}): Answers =>
  () => ({
    status: 200,
    body: answer(over),
  });

const query = (asked: readonly string[]) => new URL(asked[asked.length - 1]!).search;

describe("All players", () => {
  it("asks for the last four weeks by points, and two taps make it tight ends", async () => {
    const { asked } = page(ok());
    await screen.findByRole("table");
    expect(query(asked)).toBe("?user=me&over=4&sort=points&page=1");
    fireEvent.click(screen.getByRole("button", { name: "TE" }));
    await waitFor(() => expect(query(asked)).toContain("position=TE"));
  });

  it("asks again for each choice and says which column is sorted", async () => {
    const { asked } = page(ok());
    await screen.findByRole("table");
    fireEvent.click(screen.getByRole("button", { name: "Season" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Free players only" }));
    fireEvent.click(screen.getByRole("button", { name: "Per game" }));
    await waitFor(() =>
      expect(query(asked)).toBe("?user=me&who=free&over=season&sort=per_game&page=1"),
    );
    const sorted = document.querySelectorAll("th[aria-sort]");
    expect(sorted).toHaveLength(1);
    expect(sorted[0]?.textContent).toBe("Per game");
    expect(sorted[0]?.getAttribute("aria-sort")).toBe("descending");
    fireEvent.click(screen.getByRole("button", { name: "Player" }));
    await waitFor(() => expect(sorted.length && query(asked)).toContain("sort=name"));
    expect(screen.getByRole("columnheader", { name: "Player" }).getAttribute("aria-sort")).toBe(
      "ascending",
    );
  });

  it("shows more under what is there, and a new choice starts again", async () => {
    const { asked } = page((url) => {
      const at = Number(url.searchParams.get("page"));
      return {
        status: 200,
        body: answer({ total: 2, more: at === 1, page: at, players: [row(`Player ${at}`)] }),
      };
    });
    fireEvent.click(await screen.findByRole("button", { name: "Show more (1 left)" }));
    await screen.findByText("Player 2");
    expect(screen.getByText("Player 1")).toBeTruthy();
    // The button is gone with the last page: a keyboard is left on the first new row.
    await waitFor(() => expect(document.activeElement?.textContent).toContain("Player 2"));
    expect(document.activeElement?.tagName).toBe("TR");
    fireEvent.click(screen.getByRole("button", { name: "RB" }));
    await waitFor(() => expect(query(asked)).toContain("page=1"));
    await waitFor(() => expect(screen.queryByText("Player 2")).toBeNull());
  });

  it("says the weeks counted, who has him, and who couldn't be listed", async () => {
    page(
      ok({
        hidden: 2,
        players: [row("Bo Baker", { status: "taken", owner: "The Rivals", points: null })],
      }),
    );
    const table = await screen.findByRole("table");
    expect(document.body.textContent).toContain("Points scored in weeks 5 to 8");
    expect(document.body.textContent).toContain("2 players are left out");
    expect(within(table).getByRole("rowheader").textContent).toContain("The Rivals");
    expect(within(table).getAllByRole("cell")[0]?.textContent).toBe("–");
  });

  it("names a free player who can't just be added as Waivers does", () => {
    expect(holder(row("a", { addable: "claim" }))).toBe("On waivers");
    expect(holder(row("a", { addable: "no" }))).toBe("Can't add today");
    expect(holder(row("a", { addable: "unknown" }))).toBe("Free");
    expect(holder(row("a", { status: "yours" }))).toBe("Yours");
  });

  it("points to the Board before week 1", async () => {
    page(ok({ weeks: 0, total: 0, players: [] }));
    const link = await screen.findByRole("link", { name: "Open the Board" });
    expect(link.getAttribute("href")).toBe("/app/board/");
  });

  it("says why when the league can't be read, and offers to ask again when it failed", async () => {
    page(() => ({ status: 409, body: { detail: "this league's season is over" } }));
    await screen.findByText("This season is over. The pages under More still work.");
    cleanup();
    forgetChoices();
    let tries = 0;
    page(() => (tries++ === 0 ? { status: 500, body: null } : { status: 200, body: answer() }));
    fireEvent.click(await screen.findByRole("button", { name: /Try again/ }));
    await screen.findByRole("table");
  });

  it("has nothing to list for a Yahoo league", () => {
    page(ok(), { platform: "yahoo" });
    expect(screen.getByRole("heading").textContent).toBe("Not for Yahoo leagues yet");
  });

  it("goes back to Waivers under a thumb", () => {
    expect(besideOf("players", -1)).toBe("waivers");
    expect(besideOf("players", 1)).toBeNull();
  });

  it("builds the address for both sites", () => {
    const asking = { leagueId: "1", serverUrl: "", token: "", fetch: null as never };
    const choices = {
      position: "QB",
      freeOnly: false,
      over: "1",
      sort: "ahead",
      show: "points",
    } as const;
    expect(listPath({ ...asking, platform: "espn", username: null }, choices, 2)).toBe(
      "/api/v1/espn/leagues/1/players?position=QB&over=1&sort=ahead&page=2",
    );
  });
});

describe("All players, Use", () => {
  const USE = {
    snaps: 81,
    touches: 12,
    targets: 30,
    carries: 0,
    nearGoal: 4,
    catches: 12,
    yards: 140,
    touchdowns: null,
    passes: null,
    passYards: null,
    passTouchdowns: null,
    interceptions: null,
  };
  const used = ok({ players: [row("Ada Able", { use: USE, games: 3 })] });
  const heads = () => screen.getAllByRole("columnheader").map((h) => h.textContent);
  const phone = () =>
    screen
      .getAllByRole("columnheader")
      .filter((h) => !h.classList.contains("otl-all-wide"))
      .map((h) => h.querySelector("button")?.textContent ?? "");

  it("asks for use sorted by touches, and shows a dash for what isn't said", async () => {
    const { asked } = page(used);
    fireEvent.click(await screen.findByRole("button", { name: "Use" }));
    await waitFor(() => expect(query(asked)).toContain("sort=touches&show=use"));
    await screen.findByText("81%");
    expect(phone()).toEqual([
      "Player",
      "SnapsShare of snaps",
      "Touches",
      "YardsRushing and receiving yards",
    ]);
    expect(heads()).toHaveLength(5);
    const cells = within(screen.getByRole("table")).getAllByRole("cell");
    expect(cells.map((c) => c.textContent)).toEqual(["81%", "12", "140", "–"]);
    expect(within(screen.getByRole("table")).getByRole("rowheader").textContent).toContain(
      "in 3 games",
    );
    expect(document.body.textContent).toContain("given to do in weeks 5 to 8");
  });

  it("follows the position, and keeps the sorted column on a phone", async () => {
    const { asked } = page(used);
    fireEvent.click(await screen.findByRole("button", { name: "Use" }));
    fireEvent.click(screen.getByRole("button", { name: "WR" }));
    await waitFor(() => expect(query(asked)).toContain("position=WR"));
    await screen.findByRole("button", { name: /Catches/ });
    expect(query(asked)).toContain("sort=targets");
    fireEvent.click(screen.getByRole("button", { name: /Catches/ }));
    await waitFor(() => expect(query(asked)).toContain("sort=catches"));
    await waitFor(() =>
      expect(phone()).toEqual(["Player", "SnapsShare of snaps", "Targets", "Catches"]),
    );
    fireEvent.click(screen.getByRole("button", { name: "QB" }));
    await waitFor(() => expect(query(asked)).toContain("position=QB&over=4&sort=passes"));
  });

  it("isn't offered for kickers and defenses, and Points comes back with its sort", async () => {
    const { asked } = page(used);
    fireEvent.click(await screen.findByRole("button", { name: "Use" }));
    fireEvent.click(screen.getByRole("button", { name: "K" }));
    await waitFor(() => expect(query(asked)).toContain("position=K&over=4&sort=points&page=1"));
    expect(query(asked)).not.toContain("show=use");
    expect(screen.queryByRole("button", { name: "Use" })).toBeNull();
  });
});

describe("All players after the season", () => {
  it("shows the whole season, with no week ahead and no shorter periods", async () => {
    page(ok({ over: "This league's season ended after week 17.", firstWeek: 1, weeks: 17 }));
    await screen.findByRole("table");
    const season = screen.getByRole("button", { name: "Season" });
    expect(season.getAttribute("aria-pressed")).toBe("true");
    for (const gone of ["Last 4 weeks", "Last week", "This week"]) {
      expect(screen.queryByRole("button", { name: gone })).toBeNull();
    }
    expect(screen.queryByRole("columnheader", { name: "Bye" })).toBeNull();
    expect(screen.getByRole("checkbox", { name: "Free players only" })).toBeTruthy();
  });
});
