/** Where a player stands at his position (#1967). */
import { describe, expect, it } from "vitest";

import { CHART_PLAYERS, standingOf, type Draft } from "../src/board/standing";
import type { BoardPlayer } from "../src/core/api.gen";
import { spotPicks } from "../src/core/pick-order";

const rb = (n: number, value: number, tier: number, more: Partial<BoardPlayer> = {}) =>
  ({
    playerId: `${n}`,
    name: `Back ${n}`,
    position: "RB",
    team: "KC",
    value,
    valueRank: n,
    positionTier: tier,
    overallTier: tier,
    adp: null,
    injury: null,
    ...more,
  }) as BoardPlayer;

const BACKS = [rb(1, 90, 1), rb(2, 84, 2), rb(3, 80, 2), rb(4, 70, 2), rb(5, 56, 3)];
const WIDE = { ...rb(9, 99, 1), playerId: "w", position: "WR" };
const ALL = [WIDE, ...BACKS];
const DRAFT: Draft = { teams: 12, auction: false, picks: [] };
const of = (n: number, players = ALL, draft = DRAFT) =>
  standingOf(
    players.find((p) => p.playerId === `${n}`)!,
    players,
    draft,
  );
const ids = (players: readonly BoardPlayer[]) => players.map((p) => p.playerId);

describe("standingOf", { timeout: 5000 }, () => {
  it("first of his position, alone in his tier", () => {
    const first = of(1);
    expect(first.title).toBe("Running backs by value");
    expect(first.rank).toBe("RB1");
    expect(first.sentences).toEqual([
      "Next: Back 2, 6 points of value less.",
      "Last of tier 1. The next tier starts 6 lower.",
    ]);
    expect(ids(first.near)).toEqual(["1", "2", "3"]);
    expect(first.bars.map((b) => b.him)).toEqual([true, false, false, false, false]);
    expect(first.bars.map((b) => b.newTier)).toEqual([false, true, false, false, true]);
    expect(first.bars[0]?.height).toBe(1);
  });

  it("middle of a tier", () => {
    expect(of(2).sentences).toEqual([
      "Next: Back 3, 4 points of value less.",
      "2 more in his tier after him.",
    ]);
    expect(ids(of(3).near)).toEqual(["1", "2", "3", "4", "5"]);
  });

  it("last of a tier, and last of all", () => {
    expect(of(4).sentences[1]).toBe("Last of tier 2. The next tier starts 14 lower.");
    expect(of(5).sentences).toEqual(["Last of tier 3."]);
    expect(ids(of(5).near)).toEqual(["3", "4", "5"]);
  });

  it("leaves an injured player out of next and of the tier's count", () => {
    const players = [BACKS[0]!, rb(2, 88, 0, { injury: "IR" }), rb(3, 80, 1)];
    const first = of(1, players);
    expect(first.sentences).toEqual([
      "Next: Back 3, 10 points of value less.",
      "1 more in his tier after him.",
    ]);
    expect(first.bars.map((b) => b.newTier)).toEqual([false, false, false]);
    expect(of(2, players).sentences).toEqual(["Next: Back 3, 8 points of value less."]);
  });

  it("draws no chart for fewer than three, and still says what there is", () => {
    const two = of(1, BACKS.slice(0, 2));
    expect(two.bars).toEqual([]);
    expect(two.sentences[0]).toContain("Next: Back 2");
    expect(of(1, BACKS.slice(0, 1)).sentences).toEqual(["Last of tier 1."]);
  });

  it("says equal values and one point as they read", () => {
    const players = [rb(1, 80.4, 1), rb(2, 79.6, 1), rb(3, 79, 1)];
    expect(of(1, players).sentences[0]).toBe("Next: Back 2, the same value.");
    expect(of(2, players).sentences[0]).toBe("Next: Back 3, 1 point of value less.");
  });

  it("never draws a height under 0, and no chart past its end", () => {
    const many = Array.from({ length: CHART_PLAYERS + 4 }, (_, i) => rb(i + 1, 20 - i, 1));
    expect(of(1, many).bars).toHaveLength(CHART_PLAYERS);
    expect(Math.min(...of(1, many).bars.map((b) => b.height))).toBe(0);
    expect(of(CHART_PLAYERS + 1, many).bars).toEqual([]);
    expect(of(CHART_PLAYERS + 1, many).near).toHaveLength(5);
  });

  it("says the pick nearest his usual one, when the spot is known", () => {
    const players = [rb(1, 90, 1, { adp: 28 }), ...BACKS.slice(1)];
    expect(of(1, players).pick).toBe(""); // a tile of the view already says his usual pick
    const picks = spotPicks(12, 15, 7, false);
    expect(of(1, players, { ...DRAFT, picks }).pick).toBe(
      "Your pick nearest his usual one is 3.07.",
    );
    expect(of(1, players, { ...DRAFT, auction: true, picks }).pick).toBe("");
    expect(of(2, players).pick).toBe("");
  });

  it("works for a rookie-only list and a defense", () => {
    const defenses = [1, 2, 3].map((n) => rb(n, 9 - n, 1, { position: "DEF" }));
    expect(of(1, defenses).title).toBe("Defenses by value");
    expect(of(1, defenses).bars).toHaveLength(3);
  });
});
