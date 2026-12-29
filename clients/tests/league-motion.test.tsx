/** What moves on the League pages when a newer answer comes in: the numbers that changed and
 * the rows that moved up, nothing on the first drawing, and nothing that stayed the same. */
import { cleanup, render } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { LineupOut, LineupPlayerOut, LineupSwapOut } from "../src/core/api.gen";
import { LineupView } from "../src/league/Lineup";
import { MatchupCard } from "../src/league/MatchupCard";

let moved: string[] = [];
const ROW = 60;

beforeEach(() => {
  moved = [];
  Element.prototype.animate = function (this: Element, frames: Keyframe[]) {
    // A card that got shorter keeps its color, which is no movement of its own.
    if (!("boxShadow" in (frames[0] ?? {}))) moved.push(this.textContent ?? "");
    return {} as Animation;
  };
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
    const rows = [...(this.parentElement?.children ?? [])];
    return { top: this.hasAttribute("data-row") ? rows.indexOf(this) * ROW : 0 } as DOMRect;
  });
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  Reflect.deleteProperty(Element.prototype, "animate");
});

const player = (name: string): LineupPlayerOut => ({
  playerId: name,
  name,
  position: "WR",
  team: "KC",
  injury: null,
  projected: 10,
  low: 3,
  high: 18,
  counted: null,
  locked: false,
});

const swap = (name: string): LineupSwapOut => ({
  start: player(name),
  sit: null,
  pointsChange: 3,
  oddsChange: null,
  moves: [],
});

const LINEUP = {
  week: 16,
  team: "Little Lambs",
  opponent: "Rams",
  noOdds: null,
  notes: [],
  startersKnown: true,
  fine: false,
  oddsSet: 0.63,
  oddsBest: 0.63,
  oddsIfTheyFix: null,
  pointsSet: 96.4,
  pointsBest: 110.2,
  weeklySource: "sleeper",
  opponentPoints: 118.6,
  holes: [],
  changes: [swap("Flowers"), swap("Nabers"), swap("Olave")],
  upside: null,
  closeCalls: [],
  best: [{ slot: "WR", player: player("Flowers") }],
  projectionsAt: null,
} as unknown as LineupOut;

describe("the matchup, read again", () => {
  const card = (lineup: LineupOut) => <MatchupCard lineup={lineup} changes={0} />;

  it("moves the score and the chance that changed, and nothing else", () => {
    const { rerender } = render(card(LINEUP));
    expect(moved).toEqual([]);
    rerender(card({ ...LINEUP, pointsSet: 101.2, oddsSet: 0.71, oddsBest: 0.71 }));
    expect(moved).toEqual(["101.2", "71%"]);
  });

  it("moves nothing when the new answer says the same", () => {
    const { rerender } = render(card(LINEUP));
    rerender(card({ ...LINEUP }));
    expect(moved).toEqual([]);
  });

  it("moves the result in when the last game ends", () => {
    const live = { known: true, left: 1, opponentLeft: 0, points: 120, opponentPoints: 118.6 };
    const at = (left: number) => card({ ...LINEUP, live: { ...live, left } } as LineupOut);
    const { rerender } = render(at(1));
    rerender(at(0));
    expect(moved).toEqual(["You won by 1.4."]);
  });
});

describe("the lineup changes, read again", () => {
  it("moves the ones under a change that was made up into its place", () => {
    const view = (changes: readonly LineupSwapOut[]) => (
      <LineupView
        lineup={{ ...LINEUP, changes: [...changes] }}
        now={0}
        onRefresh={() => undefined}
      />
    );
    const { rerender } = render(view(LINEUP.changes));
    expect(moved).toEqual([]);
    rerender(view(LINEUP.changes.slice(1)));
    expect(moved.map((text) => /Nabers|Olave/.exec(text)?.[0])).toEqual(["Nabers", "Olave"]);
  });
});
