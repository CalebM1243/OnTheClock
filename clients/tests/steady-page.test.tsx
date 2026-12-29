/** The Steady page (issue #2229): the order, the words, and which list it asks for. */
import { PlayerOpener } from "../src/player/Tap";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { SteadyListOut, SteadyRowOut } from "../src/core/api.gen";
import type { LeagueSetup } from "../src/site/league-setup";
import { SteadyApp } from "../src/steady/SteadyApp";
import {
  countedLine,
  emptyLine,
  leaguePath,
  loadSteady,
  openPath,
  sorted,
  topLine,
} from "../src/steady/load";
import { FIRST, SteadyList } from "../src/steady/SteadyPage";

afterEach(cleanup);

function row(name: string, over: Partial<SteadyRowOut> = {}): SteadyRowOut {
  return {
    playerId: name,
    name,
    team: "KC",
    mine: false,
    games: 6,
    missed: 0,
    median: 12,
    low: 10,
    high: 14,
    best: 20,
    worst: 4,
    reached: [4, 2, 1],
    starterWeeks: 3,
    played: [1, 2, 3, 4, 5, 6].map((week) => ({ week, points: week * 3, fewSnaps: week === 1 })),
    ...over,
  };
}

function list(over: Partial<SteadyListOut> = {}): SteadyListOut {
  return {
    scored: true,
    weeks: 8,
    fewest: 6,
    position: "RB",
    marks: [10, 15, 20],
    starters: 24,
    team: null,
    season: 2026,
    last: false,
    seasons: [2026],
    started: true,
    countedIn: null,
    players: [
      row("Wild Will", { median: 14, low: 2, high: 30, reached: [3, 3, 3] }),
      row("Even Evan", { median: 12, low: 11, high: 13, mine: true }),
    ],
    ...over,
  };
}

const names = (): string[] =>
  screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent ?? "");

describe("the order", () => {
  const rows = list().players;
  it.each([
    ["steady", "Even Evan"],
    ["median", "Wild Will"],
    [2, "Wild Will"],
    [0, "Even Evan"],
  ] as const)("sorted by %s puts %s first", (sort, first) => {
    expect(sorted(rows, sort)[0]?.name).toBe(first);
  });
});

describe("the list", () => {
  it("says counts and not shares, and marks mine", () => {
    render(<SteadyList list={list({ team: "steadier" })} />);
    expect(names()).toEqual(["Even EvanYours", "Wild Will"]);
    expect(document.body.textContent).toContain("4 of 6 with 10+");
    expect(document.body.textContent).toContain("3 of 6 in the week's top 24");
    expect(document.body.textContent).toContain("steadier than most teams' in your league so far");
    expect(document.body.textContent).not.toMatch(/%|\bsafe\b|risky/i);
  });

  it("gives each player a picture, and his position and club under the name", () => {
    const page = render(<SteadyList list={list()} />).container;
    expect(page.querySelectorAll(".ostd-row .op-pic")).toHaveLength(2);
    const meta = page.querySelector(".ostd-row .op-meta");
    expect(meta?.querySelector("[data-pos]")?.textContent).toBe("RB");
    expect(meta?.textContent).toContain("KC");
  });

  it("opens him from his name's side, apart from His games", () => {
    render(
      <PlayerOpener platform="sleeper">
        <SteadyList list={list()} />
      </PlayerOpener>,
    );
    const first = document.querySelector(".ostd-row") as HTMLElement;
    const tap = first.querySelector(".ostd-who.ot-taps .ot-tap");
    expect(tap?.getAttribute("aria-label")).toMatch(/, player details$/);
    expect(first.querySelector("details")?.closest(".ot-taps")).toBeNull();
  });

  it("shows only my team when asked", () => {
    render(<SteadyList list={list()} />);
    fireEvent.click(screen.getByLabelText("Your team only"));
    expect(names()).toEqual(["Even EvanYours"]);
  });

  it("opens a table of his games, with the short ones said", async () => {
    render(<SteadyList list={list()} />);
    const fold = document.querySelector("details") as HTMLDetailsElement;
    fold.open = true;
    fireEvent(fold, new Event("toggle"));
    const table = await within(fold).findByRole("table");
    expect(table.textContent).toContain("3 (few snaps)");
    expect(within(table).getAllByRole("row")).toHaveLength(7);
  });

  it("holds the rest back until asked", () => {
    const many = Array.from({ length: FIRST + 3 }, (_, i) => row(`P${i}`));
    render(<SteadyList list={list({ players: many })} />);
    expect(names()).toHaveLength(FIRST);
    fireEvent.click(screen.getByRole("button", { name: `Show all ${FIRST + 3}` }));
    expect(names()).toHaveLength(FIRST + 3);
  });

  it.each([
    [{ scored: false, weeks: 0, players: [] }, "once a season is under way"],
    [{ weeks: 4, players: [] }, "after 6 games. 4 weeks are counted so far."],
    [{ weeks: 1, players: [] }, "1 week is counted"],
  ])("says why it is empty", (over, words) => {
    expect(emptyLine(list(over))).toContain(words);
  });
});

const setup = (source: LeagueSetup["source"]): LeagueSetup =>
  ({ source, scoring: "std" }) as LeagueSetup;

describe("which list is asked for", () => {
  it("is the league's where there is one it can read", () => {
    expect(leaguePath(setup({ kind: "espn", id: "7" }), "", "RB")).toContain("/espn/leagues/7/");
    expect(leaguePath(setup({ kind: "sleeper", id: "9" }), "me", "TE")).toBe(
      "/api/v1/sleeper/leagues/9/steady?user=me&position=TE",
    );
    expect(leaguePath(setup({ kind: "sleeper", id: "9" }), "", "TE")).toBeNull();
    expect(leaguePath(setup({ kind: "typed" }), "me", "TE")).toBeNull();
    expect(openPath(setup({ kind: "typed" }), "QB")).toContain("scoring=standard");
  });

  it("falls back to the open list when the league can't be read", async () => {
    const asked: string[] = [];
    const found = await loadSteady(
      (url) => {
        asked.push(url);
        const status = url.includes("/espn/") ? 404 : 200;
        return Promise.resolve({ status, json: () => Promise.resolve(list()) });
      },
      "https://example.test",
      "k",
      setup({ kind: "espn", id: "7" }),
      "",
      "RB",
    );
    expect(found).toMatchObject({ kind: "ok", league: false, unread: true });
    expect(asked).toHaveLength(2);
  });
});

describe("the page's own league", () => {
  it("asks about the Sleeper league connected on the League page", async () => {
    const kept: Record<string, string> = {
      "ontheclock.league.v1": JSON.stringify({
        leagueId: "123456789012345678",
        username: "me",
        name: "Ours",
      }),
    };
    const asked: string[] = [];
    render(
      <SteadyApp
        serverUrl="https://example.test"
        storage={{
          getItem: (key) => kept[key] ?? null,
          setItem: (key, value) => void (kept[key] = value),
        }}
        fetch={(url) => {
          asked.push(url);
          return Promise.resolve({ status: 200, json: () => Promise.resolve(list()) });
        }}
      />,
    );
    await waitFor(() =>
      expect(asked[0]).toContain("/sleeper/leagues/123456789012345678/steady?user=me"),
    );
  });
});

describe("last season (#2780)", () => {
  const old = { season: 2025, last: true, seasons: [2025], started: false } as const;

  function page(answer: (url: string) => SteadyListOut, leagueStatus = 200) {
    const kept: Record<string, string> = {
      "ontheclock.league.v1": JSON.stringify({
        leagueId: "123456789012345678",
        username: "me",
        name: "Ours",
      }),
    };
    const asked: string[] = [];
    render(
      <SteadyApp
        serverUrl="https://example.test"
        storage={{
          getItem: (key) => kept[key] ?? null,
          setItem: (key, value) => void (kept[key] = value),
        }}
        fetch={(url) => {
          asked.push(url);
          const status = url.includes("/leagues/") ? leagueStatus : 200;
          return Promise.resolve({ status, json: () => Promise.resolve(answer(url)) });
        }}
      />,
    );
    return asked;
  }

  it("says which season it is, with no switch while there is one", async () => {
    page(() => list(old));
    expect(await screen.findByRole("heading", { name: "2025 season" })).toBeTruthy();
    expect(screen.queryByRole("group", { name: "Season" })).toBeNull();
    expect(document.body.textContent).toContain("gave a good week in the 2025 season");
  });

  it("switches between the two once both have a list", async () => {
    const asked = page((url) =>
      url.includes("season=2025")
        ? list({ ...old, seasons: [2025, 2026], started: true })
        : list({ seasons: [2025, 2026] }),
    );
    fireEvent.click(await screen.findByRole("button", { name: "2025" }));
    expect(await screen.findByRole("heading", { name: "2025 season" })).toBeTruthy();
    expect(asked[asked.length - 1]).toContain("&season=2025");
    expect(screen.getByRole("button", { name: "2025" }).getAttribute("aria-pressed")).toBe("true");
  });

  it("doesn't call the league unreadable before the season starts", async () => {
    page(() => list(old), 404);
    await screen.findByRole("heading", { name: "2025 season" });
    expect(document.body.textContent).not.toContain("can't be read");
  });

  it("still does once it has started", async () => {
    page(() => list(), 404);
    await screen.findByRole("heading", { name: "2026 season" });
    expect(document.body.textContent).toContain("can't be read right now");
  });

  it("says what a league with its own scoring is counted in", () => {
    expect(countedLine(list())).toBeNull();
    expect(countedLine(list({ countedIn: "half" }))).toBe(
      "Counted in half-PPR scoring. Your league's scoring is different.",
    );
    expect(topLine(null)).toContain("so far");
  });
});
