// @vitest-environment happy-dom
/** The stats page's chart (issue #3110): the line, the names, what is missing, the address
 * and the list that says the same as the drawing. */
import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { StatRowOut } from "../src/core/api.gen";
import { queryOf, START, viewOf } from "../src/playerstats/address";
import { StatsChart, type ChartProps } from "../src/playerstats/Chart";
import {
  dotsOf,
  ends,
  farthest,
  kept,
  lineOf,
  over,
  placeNames,
  shortName,
  usualWords,
} from "../src/playerstats/chart-math";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const row = (n: number, targets: number | null, points: number): StatRowOut => ({
  playerId: `${n}`,
  name: `Made Up${n}`,
  position: "WR",
  team: "KC",
  clubs: [],
  games: 10,
  points,
  completions: null,
  attempts: null,
  passYards: null,
  passTouchdowns: null,
  interceptions: null,
  carries: null,
  rushYards: null,
  rushTouchdowns: null,
  targets,
  catches: 1,
  recYards: 10,
  recTouchdowns: 1,
  snaps: null,
  nearGoal: null,
});

/** Ten on the line points = 2 × targets, one far above it and one far below. */
const ROWS = [
  ...Array.from({ length: 10 }, (_, i) => row(i + 1, 10 * (i + 1), 20 * (i + 1))),
  row(11, 50, 160),
  row(12, 60, 60),
];

describe("the line", () => {
  it("is least squares, worked by hand", () => {
    // x 1..10 and y = 3 + 2x: the line is exactly that.
    const dots = dotsOf(
      Array.from({ length: 10 }, (_, i) => row(i + 1, i + 1, 3 + 2 * (i + 1))),
      "targets",
      "points",
      false,
    );
    const line = lineOf(dots)!;
    expect(line.a).toBeCloseTo(3);
    expect(line.b).toBeCloseTo(2);
    expect(usualWords(dots[0]!, line, "points")).toBe("Right at the usual amount");
  });

  it("is not drawn under ten dots, or when all stand on one value", () => {
    expect(lineOf(dotsOf(ROWS.slice(0, 9), "targets", "points", false))).toBeNull();
    expect(lineOf(dotsOf([row(1, 5, 1)], "targets", "points", false))).toBeNull();
    const same = Array.from({ length: 12 }, (_, i) => row(i, 7, i));
    expect(lineOf(dotsOf(same, "targets", "points", false))).toBeNull();
  });

  it("names the furthest and lists those above and below the same way", () => {
    const dots = dotsOf(ROWS, "targets", "points", false);
    const line = lineOf(dots)!;
    expect(
      farthest(dots, line, 2)
        .map((d) => d.row.name)
        .sort(),
    ).toEqual(["Made Up11", "Made Up12"]);
    const { above, below } = ends(dots, line);
    expect(above[0]!.row.name).toBe("Made Up11");
    expect(below[0]!.row.name).toBe("Made Up12");
    expect(over(above[0]!, line)).toBeGreaterThan(0);
    expect(usualWords(below[0]!, line, "points")).toMatch(/fewer points than usual$/);
  });
});

describe("the dots", () => {
  it("leaves out a player with a number missing, and says a season lacks a column", () => {
    const dots = dotsOf([row(1, null, 5), row(2, 3, 5)], "targets", "points", false);
    expect(dots.map((d) => d.row.playerId)).toEqual(["2"]);
    expect(kept(ROWS, "snaps")).toBe(false);
    expect(kept(ROWS, "targets")).toBe(true);
  });

  it("keeps the best 60 at a position across until all are asked for", () => {
    const many = Array.from({ length: 70 }, (_, i) => row(i + 1, i + 1, i));
    expect(dotsOf(many, "targets", "points", false)).toHaveLength(60);
    expect(dotsOf(many, "targets", "points", false)[0]!.x).toBe(11);
    expect(dotsOf(many, "targets", "points", true)).toHaveLength(70);
  });

  it("moves names apart and drops one with no room", () => {
    const named = Array.from({ length: 12 }, () => ({ x: 100, y: 100, words: "M. Up" }));
    const placed = placeNames(named, { x: 0, y: 0, w: 200, h: 200 }, () => 40);
    expect(placed.length).toBeGreaterThan(2);
    expect(placed.length).toBeLessThan(12);
    for (const [i, a] of placed.entries())
      for (const b of placed.slice(i + 1))
        expect(a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h).toBe(
          false,
        );
    // Nor does a name lie on another man's dot: it goes to the other side of its own.
    const dot = { x: 104, y: 95, w: 16, h: 10 };
    const [beside] = placeNames(named.slice(0, 1), { x: 0, y: 0, w: 200, h: 200 }, () => 40, [dot]);
    expect(beside).toMatchObject({ x: 52, y: 93 });
    expect(shortName("Ja'Marr Chase")).toBe("J. Chase");
    expect(shortName("Bills")).toBe("Bills");
  });
});

describe("the address", () => {
  it("goes there and back, and ignores what it can't read", () => {
    const view = { ...START, chart: true, x: "carries", y: "touchdowns", all: true, vs: true };
    expect(viewOf(queryOf(view))).toEqual(view);
    expect(queryOf(START)).toBe("");
    expect(viewOf("?chart=1&x=nonsense")).toMatchObject({ x: "targets", y: "points" });
  });
});

describe("the chart", () => {
  const draw = (rows: readonly StatRowOut[], more: Partial<ChartProps> = {}) => {
    const onPick = vi.fn();
    render(
      <StatsChart
        rows={rows}
        view={{ ...START, chart: true }}
        season={2026}
        scoring="ppr"
        whose={null}
        onPick={onPick}
        server={{ fetch: vi.fn(), serverUrl: "", token: "" }}
        before={() => Promise.resolve(null)}
        {...more}
      />,
    );
    return onPick;
  };

  it("lists under the drawing what is furthest from the line", () => {
    draw(ROWS);
    const above = screen.getByRole("heading", { name: "Furthest above the line" }).parentElement!;
    expect(within(above).getAllByRole("listitem")[0]!.textContent).toContain("Made Up11");
  });

  it("walks the dots with the arrows and shows everyone on one spot", () => {
    draw([row(1, 5, 5), row(2, 5, 5), row(3, 9, 9)]);
    fireEvent.keyDown(screen.getByRole("group", { name: /arrow keys/ }), { key: "ArrowRight" });
    const card = document.querySelector(".otpc-card")!;
    expect(card.textContent).toContain("Made Up1");
    expect(card.textContent).toContain("Made Up2");
  });

  it("grays out a pair the season has no numbers for, and picks another", () => {
    const onPick = draw(ROWS);
    expect(screen.getByRole("button", { name: "Snaps and points" })).toHaveProperty(
      "disabled",
      true,
    );
    fireEvent.click(screen.getByRole("button", { name: "Yards and touchdowns" }));
    expect(onPick).toHaveBeenCalledWith({ x: "yards", y: "touchdowns" });
  });

  it("draws one dot without a line", () => {
    draw([row(1, 5, 5)]);
    expect(screen.getByText("The line is drawn from 10 players up.")).toBeTruthy();
  });
});
