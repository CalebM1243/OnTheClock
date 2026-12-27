// "Around the league" on This week: the league's other scores (issue #1428).
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { AroundOut, LineupOut, TeamScoreOut } from "../src/core/api.gen";
import { AroundLeague, callOf, winnerOf } from "../src/league/AroundLeague";
import { ThisWeekView } from "../src/league/ThisWeek";

afterEach(cleanup);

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
  it("is closed, and lists a game a row with mine first and marked", () => {
    const page = around();
    expect(page.querySelector("details")?.open).toBe(false);
    expect(words(page.querySelector("summary"))).toBe("Around the league");
    const rows = [...page.querySelectorAll(".otl-games > li")];
    expect(rows.map((row) => [...row.querySelectorAll(".otl-gameside")].map(words))).toEqual([
      ["Gravy Boat 4 left 88.4", "Sunday Scaries 5 left 74.9"],
      ["Fourth and Long Done 101.3", "Waiver Wolves Done 99.0"],
    ]);
    expect(page.querySelectorAll("[data-mine]")).toHaveLength(1);
    expect(rows[0]?.querySelector("[data-mine]")).not.toBeNull();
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
    const calls = [...around({ games }).querySelectorAll(".otl-gamecall")];
    expect(calls.map(words)).toEqual([
      "Sunday Scaries 70% to win, projected 140.0 to 131.2",
      "Fourth and Long >99% to win, projected 71.3 to 20.0",
      "Even, projected 20.0 to 20.0",
    ]);
    expect(calls.map((call) => words(call.querySelector("b")))).toEqual([
      "Sunday Scaries",
      "Fourth and Long",
      "",
    ]);
    // The rows themselves are as they were.
    expect(words(calls[0]?.parentElement?.querySelector(".otl-gameside"))).toBe(
      "Gravy Boat 4 left 88.4",
    );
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
      ["Gravy Boat", "Sunday Scaries"],
      ["Fourth and Long", "Waiver Wolves"],
    ]);
    expect([...page.querySelectorAll(".otl-gamecall")].map(words)).toEqual([
      "Sunday Scaries 70% to win, projected 140.0 to 131.2",
    ]);
    // An answer kept from before this existed has no such field: scores as ever.
    const old = { ...AROUND, before: undefined } as unknown as AroundOut;
    expect(
      render(<AroundLeague around={old} mine="1" now={NOW} />).container.textContent,
    ).toContain("4 left");
  });

  it("makes no call for a decided game, or without a forecast", () => {
    expect(around().querySelector(".otl-gamecall")).toBeNull(); // AROUND has none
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
    expect(lost).toEqual(["Waiver Wolves Done 99.0"]);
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
});
