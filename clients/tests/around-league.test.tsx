// "Around the league" on This week: the league's other scores (issue #1428).
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { AroundOut, LineupOut, TeamScoreOut } from "../src/core/api.gen";
import { AroundLeague } from "../src/league/AroundLeague";
import { callOf, winnerOf } from "../src/league/around-words";
import { tilesOf, underOf } from "../src/league/ScoreStrip";
import { ThisWeekView } from "../src/league/ThisWeek";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const NOW = Date.parse("2026-12-27T21:00:00Z");
const side = (
  id: number,
  name: string,
  points: number | null,
  left: number | null,
  projected: number | null = null,
  chance: number | null = null,
) => ({ teamId: String(id), name, points, left, projected, chance }) satisfies TeamScoreOut;
const game = (first: TeamScoreOut, second: TeamScoreOut) => ({ first, second });
const AROUND: AroundOut = {
  games: [
    game(side(1, "Gravy Boat", 88.4, 4), side(2, "Sunday Scaries", 74.9, 5)),
    game(side(3, "Fourth and Long", 101.25, 0), side(4, "Waiver Wolves", 99, 0)),
  ],
  ranked: [],
  idle: [],
  asOf: null,
  before: false,
};
const words = (node: Element | null | undefined): string =>
  (node?.textContent ?? "").replace(/\s+/g, " ").trim();
const around = (change: Partial<AroundOut> = {}, mine: string | undefined = "1") =>
  render(<AroundLeague around={{ ...AROUND, ...change }} mine={mine} now={NOW} />)
    .container as HTMLElement;

describe("around the league", () => {
  it("stands open on a computer, a game a row with mine first and marked", () => {
    const page = around();
    expect(page.querySelector("details, button, .otl-strip")).toBeNull();
    expect(words(page.querySelector("h2"))).toBe("Around the league");
    const rows = [...page.querySelectorAll(".otl-games > li")];
    expect(rows.map((row) => [...row.querySelectorAll(".otl-gameside")].map(words))).toEqual([
      ["Gravy Boat 4 left 88.4", "Sunday Scaries 5 left 74.9"],
      ["Fourth and Long Won 101.3", "Waiver Wolves 99.0"],
    ]);
    expect(rows.map((row) => words(row.querySelector(".otl-gamehead")))).toEqual([
      "Your game 9 left to play",
      "Final",
    ]);
    expect(page.querySelectorAll("li[data-mine]")).toHaveLength(1);
    expect(rows[0]?.hasAttribute("data-mine")).toBe(true);
    // The side with fewer points so far steps back.
    expect([...page.querySelectorAll('[data-behind="true"]')].map(words)).toEqual([
      "Sunday Scaries 5 left 74.9",
      "Waiver Wolves 99.0",
    ]);
  });

  it("says who is likelier to win an open game, the likelier side's score first", () => {
    const games = [
      game(
        side(1, "Gravy Boat", 88.4, 4, 131.2, 0.3),
        side(2, "Sunday Scaries", 74.9, 5, 140, 0.7),
      ),
      game(
        side(3, "Fourth and Long", 50, 2, 71.26, 0.996),
        side(4, "Waiver Wolves", 9, 1, 20, 0.004),
      ),
      game(side(5, "Level", 10, 1, 20, 0.5), side(6, "Pegging", 10, 1, 20, 0.5)),
    ];
    const page = around({ games });
    const sides = [...page.querySelectorAll(".otl-gameside")];
    expect(sides.map(words)).toEqual([
      "Gravy Boat 4 left · proj 131.2 30% to win 88.4",
      "Sunday Scaries 5 left · proj 140.0 70% to win 74.9",
      "Fourth and Long 2 left · proj 71.3 >99% to win 50.0",
      "Waiver Wolves 1 left · proj 20.0 <1% to win 9.0",
      "Level 1 left · proj 20.0 50% to win 10.0",
      "Pegging 1 left · proj 20.0 50% to win 10.0",
    ]);
    // The likelier side's meter is the lit one; an even game lights neither.
    expect(sides.map((side) => side.getAttribute("data-favored"))).toEqual([
      "false",
      "true",
      "true",
      "false",
      "false",
      "false",
    ]);
    const meter = sides[1]?.querySelector<HTMLElement>(".otl-winbar > span");
    expect(meter?.style.width).toBe("70%");
  });

  it("keeps the chance of a game all but decided, and none once nobody is left", () => {
    const open = game(side(1, "A", 140, 1, 150, 1), side(2, "B", 90, 0, 90, 0));
    const over = game(side(3, "C", 100, 0, 100, 1), side(4, "D", 90, 0, 90, 0));
    const odds = [...around({ games: [open, over] }).querySelectorAll(".otl-sideodds")];
    expect(odds.map(words)).toEqual([">99% to win", "<1% to win"]);
    expect(words(odds[1]?.closest(".otl-gameside"))).toBe("B Done <1% to win 90.0");
  });

  it("shows the forecasts alone before the week's first kickoff", () => {
    const games = [
      game(
        side(1, "Gravy Boat", null, null, 131.2, 0.3),
        side(2, "Sunday Scaries", null, null, 140, 0.7),
      ),
      game(
        side(3, "Fourth and Long", null, null, null, null),
        side(4, "Waiver Wolves", null, null, null, null),
      ),
    ];
    const page = around({ games, before: true });
    expect(words(page.querySelector(".otl-note"))).toBe(
      "How this week's games are projected, with the lineups set now.",
    );
    const rows = [...page.querySelectorAll(".otl-games > li")];
    expect(rows.map((row) => [...row.querySelectorAll(".otl-gameside")].map(words))).toEqual([
      ["Gravy Boat 30% to win 131.2", "Sunday Scaries 70% to win 140.0"],
      ["Fourth and Long", "Waiver Wolves"],
    ]);
    expect(words(rows[1]?.querySelector(".otl-gamehead"))).toBe("Projected");
    // An answer kept from before this existed has no such field: scores as ever.
    const old = { ...AROUND, before: undefined } as unknown as AroundOut;
    expect(
      render(<AroundLeague around={old} mine="1" now={NOW} />).container.textContent,
    ).toContain("4 left");
  });

  it("makes no call for a decided game, or without a forecast", () => {
    expect(around().querySelector(".otl-sideodds")).toBeNull(); // AROUND has none
    const a = side(1, "A", 30, 0, 30, 1);
    const b = side(2, "B", 20, 0, 20, 0);
    expect(callOf(game(a, b))).toBeNull();
    expect(callOf(game({ ...a, left: 1 }, b))).toBeNull(); // settled whatever is left
    expect(callOf(game({ ...a, left: 1, chance: 0 }, b))).toBeNull();
    expect(callOf(game({ ...a, left: 1, chance: 0.6, projected: null }, b))).toBeNull();
    expect(callOf(game({ ...a, left: 1, chance: 0.6 }, { ...b, projected: null }))).toBeNull();
    // An answer kept from before the forecast existed has neither field.
    const old = { teamId: "1", name: "A", points: 3, left: 1 } as TeamScoreOut;
    expect(callOf(game(old, old))).toBeNull();
    expect(callOf(game({ ...a, left: 1, chance: 0.6 }, b))).toEqual({
      lead: "A",
      rest: "60% to win, projected 30.0 to 20.0",
    });
  });

  it("fades the loser only once nobody is left to play", () => {
    const lost = [...around().querySelectorAll('[data-lost="true"]')].map(words);
    expect(lost).toEqual(["Waiver Wolves 99.0"]);
    const [a, b] = [side(1, "A", 10, 0), side(2, "B", 10, 0)];
    expect(winnerOf(game(a, b))).toBeNull(); // a tie
    expect(winnerOf(game(a, { ...b, points: 12 }))).toBe(2);
    expect(winnerOf(game(a, { ...b, points: null }))).toBeNull();
    expect(winnerOf(game(a, { ...b, points: 12, left: null }))).toBeNull();
  });

  it("says nothing about players left where it isn't known, and a dash for no score", () => {
    const page = around({ games: [game(side(1, "A", null, null), side(2, "B", 3, 1))] });
    expect([...page.querySelectorAll(".otl-gameside")].map(words)).toEqual(["A –", "B 1 left 3.0"]);
  });

  it("ranks the teams of a guillotine league", () => {
    const ranked = [side(2, "Top", 90, 0), side(1, "Me", 80.5, 2), side(3, "Low", null, null)];
    const page = around({ games: [], ranked });
    expect([...page.querySelectorAll("li")].map(words)).toEqual([
      "1 Top 90.0 Done",
      "2 Me 80.5 2 left",
      "3 Low –",
    ]);
    expect(page.querySelector("h3")).toBeNull();
  });

  it("puts scores with no known opponent under their own heading, and names who is off", () => {
    const page = around({ ranked: [side(5, "Extra", 12, 1)], idle: ["Bye One", "Bye Two"] });
    expect(words(page.querySelector("h3"))).toBe("Other scores");
    expect(words(page.querySelector(".otl-idle"))).toBe("No game this week: Bye One, Bye Two.");
  });

  it("says how old an ESPN visit's scores are", () => {
    expect(words(around({ asOf: "2026-12-27T19:00:00Z" }))).toContain(
      "As of 2 h ago, when your league was last read on ESPN.",
    );
    cleanup();
    expect(words(around())).not.toContain("ESPN");
  });
});

describe("the row of score cards on a phone", () => {
  const strip = (change: Partial<AroundOut> = {}, mine = "1") =>
    render(<AroundLeague around={{ ...AROUND, ...change }} mine={mine} now={NOW} short />)
      .container as HTMLElement;
  const tiles = (page: HTMLElement): string[][] =>
    [...page.querySelectorAll(".otl-tile")].map((tile) => [...tile.children].map(words));
  const press = (name: string | RegExp): void => {
    fireEvent.click(screen.getByRole("button", { name }));
  };
  const focused = (): string | undefined => (document.activeElement as HTMLElement).dataset.game;
  const OPEN = game(side(5, "Extra", 40, 2), side(6, "Spare", 51.5, 1));

  it("leaves out your own game, mutes the side behind, and says who is left", () => {
    const page = strip({ games: [...AROUND.games, OPEN] });
    expect(tiles(page)).toEqual([
      ["Fourth and Long 101.3", "Waiver Wolves 99.0", "Final"],
      ["Extra 40.0", "Spare 51.5", "2 and 1 left"],
    ]);
    expect([...page.querySelectorAll('[data-behind="true"]')].map(words)).toEqual([
      "Waiver Wolves 99.0",
      "Extra 40.0",
    ]);
    expect([...page.querySelectorAll('[data-won="true"]')].map(words)).toEqual([
      "Fourth and Long 101.3",
    ]);
    expect(page.querySelector(".otl-games")).toBeNull();
    expect(page.querySelector('[data-odds="true"]')).toBeNull(); // no forecast, no meter
  });

  it("draws each side's chance under it while the game is open", () => {
    const open = game(side(5, "Extra", 40, 2, 80, 0.2), side(6, "Spare", 51.5, 1, 70, 0.8));
    const sides = [...strip({ games: [open] }).querySelectorAll<HTMLElement>(".otl-tile-side")];
    expect(sides.map((s) => [s.dataset.odds, s.style.getPropertyValue("--p")])).toEqual([
      ["true", "0.2"],
      ["true", "0.8"],
    ]);
  });

  it("opens the full list from All scores, and closes it with Fewer scores", () => {
    const page = strip();
    const all = screen.getByRole("button", { name: "All scores" });
    expect(all.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(all);
    expect(all.getAttribute("aria-expanded")).toBe("true");
    expect(words(all)).toBe("Fewer scores");
    expect(page.querySelectorAll(".otl-games > li")).toHaveLength(2);
    expect(page.querySelector(".otl-strip")).toBeNull();
    expect(document.activeElement?.hasAttribute("data-game")).toBe(false);
    press("Fewer scores");
    expect(tiles(page)).toHaveLength(1);
  });

  it("opens the list at the game of the card tapped", () => {
    strip({ games: [...AROUND.games, OPEN] });
    press(/^Extra/);
    expect(focused()).toBe("5");
    expect(screen.getByRole("button", { name: "Fewer scores" })).toBeTruthy();
    press("Fewer scores");
    press(/^Fourth/);
    expect(focused()).toBe("3");
  });

  it("stays open, or as it was, when the scores are read again", () => {
    const view = render(<AroundLeague around={AROUND} mine="1" now={NOW} short />);
    const row = view.container.querySelector(".otl-strip");
    view.rerender(<AroundLeague around={{ ...AROUND }} mine="1" now={NOW + 30_000} short />);
    expect(view.container.querySelector(".otl-strip")).toBe(row);
    press("All scores");
    view.rerender(<AroundLeague around={{ ...AROUND }} mine="1" now={NOW + 60_000} short />);
    expect(screen.getByRole("button", { name: "Fewer scores" })).toBeTruthy();
  });

  it("shows one card a team in order where no pairs are known, and focuses a tapped one", () => {
    const ranked = [side(2, "Top", 90, 0), side(1, "Me", 80.5, 2), side(3, "Low", null, null)];
    const page = strip({ games: [], ranked, asOf: "2026-12-27T19:00:00Z" });
    expect(tiles(page)).toEqual([["1 Top 90.0"], ["2 Me 80.5"], ["3 Low –"]]);
    expect(page.querySelector('[data-behind="true"]')).toBeNull();
    expect(words(page.querySelector(".otl-note"))).toContain("2 h old.");
    press(/Low/);
    expect(focused()).toBe("3");
    // Beside games, a team with no known opponent has a card and no place.
    cleanup();
    expect(tiles(strip({ ranked: [side(5, "Extra", 12, 1)] }))[1]).toEqual(["Extra 12.0"]);
  });

  it("gives the forecast before the first kickoff, and no scores", () => {
    const open = game(
      side(3, "Fourth and Long", null, null, 131.2, 0.38),
      side(4, "Waiver Wolves", null, null, 140, 0.62),
    );
    const page = strip({ games: [open], before: true });
    expect(tiles(page)).toEqual([["Fourth and Long", "Waiver Wolves", "62% for Waiver Wolves"]]);
    const even = game({ ...open.first, chance: 0.5 }, { ...open.second, chance: 0.5 });
    expect(underOf(even, true)).toBe("Even odds");
    expect(underOf(game(side(1, "A", null, null), side(2, "B", null, null)), true)).toBeNull();
  });

  it("says nothing under a game whose players left aren't known, and mutes neither of a tie", () => {
    expect(underOf(game(side(1, "A", 3, null), side(2, "B", 3, 1)), false)).toBeNull();
    const page = strip({ games: [game(side(3, "A", 7, 0), side(4, "B", 7, 0))] });
    expect(page.querySelector('[data-behind="true"], [data-won="true"]')).toBeNull();
  });

  it("is the closed card it was where there is no other game", () => {
    for (const games of [[], AROUND.games.slice(0, 1)]) {
      const page = strip({ games, idle: ["Bye One"] });
      expect(page.querySelector("details")?.open).toBe(false);
      expect(page.querySelector(".otl-strip, button")).toBeNull();
      cleanup();
    }
    expect(tilesOf({ ...AROUND, games: AROUND.games.slice(0, 1) }, 2)).toEqual([]);
  });
});

describe("on This week", () => {
  const LINEUP = {
    week: 16, team: "Gravy Boat", teamId: "1", opponent: "Sunday Scaries", noOdds: null,
    notes: [], startersKnown: true, fine: true, oddsSet: 0.6, oddsBest: 0.6,
    oddsIfTheyFix: null, pointsSet: 100, pointsBest: 100, opponentPoints: 90, holes: [],
    changes: [], upside: null, closeCalls: [], best: [], projectionsAt: "2026-12-27T20:00:00Z",
    weeklySource: "sleeper",
  } as unknown as LineupOut; // prettier-ignore
  const week = (lineup: LineupOut): void => {
    render(
      <ThisWeekView
        lineup={{ kind: "ok", lineup }}
        advice={null}
        platform="sleeper"
        onOpen={() => undefined}
        onAgain={() => undefined}
        now={NOW}
      />,
    );
  };

  it("has the row once games have begun, and none before", () => {
    week(LINEUP);
    expect(screen.queryByText("Around the league")).toBeNull();
    cleanup();
    week({ ...LINEUP, around: AROUND });
    expect(screen.getByText("Around the league")).toBeTruthy();
  });

  const columns = (two: boolean): void => {
    vi.stubGlobal("matchMedia", () => ({
      matches: two,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    }));
  };
  const BEST = [{ slot: "QB", player: null }];
  const order = (): string[] =>
    [...document.querySelectorAll(".otl-match, .otl-week, .otl-starters, .otl-otherscores")].map(
      (card) =>
        ["otl-match", "otl-starters", "otl-otherscores", "otl-week"].find((name) =>
          card.classList.contains(name),
        ) as string,
    );
  const change = {
    start: { playerId: "a", name: "A", position: "WR", team: "KC", injury: null, projected: 9 },
    sit: { playerId: "b", name: "B", position: "WR", team: "KC", injury: null, projected: 5 },
    pointsChange: 4,
    oddsChange: 0.03,
    moves: [],
  };
  const withBest = { ...LINEUP, around: AROUND, best: BEST } as unknown as LineupOut;
  const toDo = { ...withBest, fine: false, changes: [change] } as unknown as LineupOut;
  const before = { ...AROUND, before: true };
  const live = {
    points: 40, opponentPoints: 30, left: 5, opponentLeft: 4,
    rough: false, unscored: false, ended: false, known: true, asOf: null,
  }; // prettier-ignore

  it("stands after the starters in one column, after the jobs while they are held back", () => {
    columns(false);
    week(withBest);
    expect(order()).toEqual(["otl-match", "otl-week", "otl-starters", "otl-otherscores"]);
    expect(document.querySelector(".otl-strip")).not.toBeNull();
    cleanup();
    week({ ...toDo, live });
    expect(order()).toEqual(["otl-match", "otl-week", "otl-starters", "otl-otherscores"]);
    cleanup();
    week({ ...toDo, around: before });
    expect(order()).toEqual(["otl-match", "otl-week", "otl-otherscores"]);
  });

  it("stands open under the jobs in two columns", () => {
    columns(true);
    for (const lineup of [withBest, toDo, { ...toDo, around: before }]) {
      week(lineup);
      // In the jobs' column, right under them; the pickups and starters are in the other.
      expect(order().slice(0, 3)).toEqual(["otl-match", "otl-week", "otl-otherscores"]);
      expect(document.querySelector(".otl-strip, .otl-allscores")).toBeNull();
      cleanup();
    }
  });
});
