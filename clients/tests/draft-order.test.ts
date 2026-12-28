import { describe, expect, it } from "vitest";

import { BLOCK, orderBlocks, pickName, usualPick } from "../src/board/draft-order";
import { myPickNumbers } from "../src/cheatsheet/sheet";
import type { BoardPlayer, DraftContext } from "../src/core/api.gen";
import { spotPicks } from "../src/core/pick-order";

const player = (n: number, adp: number | null = n): BoardPlayer => ({
  playerId: `sleeper:${n}`,
  name: `Player ${n}`,
  position: "RB",
  team: "KC",
  points: 100,
  value: 100 - n,
  valueRank: n,
  overallTier: 1,
  positionTier: 1,
  adp,
  adpGap: 0,
  label: null,
  adpChange: null,
  injury: null,
  bye: null,
});
const players = (count: number): BoardPlayer[] =>
  Array.from({ length: count }, (_, i) => player(i + 1));
/** Each line's picks and the first player under it. */
const lines = (blocks: ReturnType<typeof orderBlocks>): [string, string | undefined][] =>
  blocks
    .filter((b) => b.picks.length > 0)
    .map((b) => [b.picks.map(pickName).join(" "), b.players[0]?.name]);

/** A draft with nothing traded, as the cheat sheet sees it. */
const context = (teams: number, rounds: number, draftType: "snake" | "linear"): DraftContext =>
  ({
    settings: { teams, rounds, draftType, reversalRound: 0 },
    slotToManagerId: Object.fromEntries(
      Array.from({ length: teams }, (_, i) => [String(i + 1), `m${i + 1}`]),
    ),
    tradedPicks: [],
  }) as unknown as DraftContext;

describe("a spot's own picks", () => {
  it.each(
    [8, 10, 12, 14].flatMap((teams) =>
      (["snake", "linear"] as const).map((type) => [teams, type] as const),
    ),
  )("match the cheat sheet's for every spot of %i teams, %s", (teams, type) => {
    for (let slot = 1; slot <= teams; slot++) {
      expect(spotPicks(teams, 16, slot, type === "linear")).toEqual(
        myPickNumbers(context(teams, 16, type), slot),
      );
    }
  });

  it("turns around in a snake and not in a linear draft", () => {
    expect(spotPicks(12, 3, 1, false).map((p) => p.pickNo)).toEqual([1, 24, 25]);
    expect(spotPicks(12, 3, 12, false).map((p) => p.pickNo)).toEqual([12, 13, 36]);
    expect(spotPicks(12, 3, 5, true).map((p) => p.pickNo)).toEqual([5, 17, 29]);
  });

  it("are none without a spot, or with one past the teams", () => {
    expect(spotPicks(12, 15, 0, false)).toEqual([]);
    expect(spotPicks(10, 15, 11, false)).toEqual([]);
  });
});

describe("the draft order", () => {
  it("puts each pick before the first player who usually goes there or later", () => {
    const blocks = orderBlocks(players(30), spotPicks(12, 3, 5, false));
    expect(lines(blocks)).toEqual([
      ["1.05", "Player 5"],
      ["2.08", "Player 20"],
      ["3.05", "Player 29"],
    ]);
    expect(blocks.flatMap((b) => b.players).map((p) => p.name)).toEqual(
      players(30).map((p) => p.name),
    );
  });

  it("names two picks at a turn on one line", () => {
    expect(lines(orderBlocks(players(30), spotPicks(12, 3, 12, false)))).toEqual([
      ["1.12", "Player 12"],
      ["2.01", "Player 13"],
    ]);
    const thin = [player(1, 1), player(2, 40)];
    expect(lines(orderBlocks(thin, spotPicks(12, 3, 12, false)))).toEqual([
      ["1.12 2.01 3.12", "Player 2"],
    ]);
  });

  it("draws no line for a pick past the end of the list", () => {
    expect(lines(orderBlocks(players(10), spotPicks(12, 15, 1, false)))).toEqual([
      ["1.01", "Player 1"],
    ]);
  });

  it("keeps players with the same usual pick in value order, both after the line", () => {
    const blocks = orderBlocks(
      [player(3, 5), player(2, 5), player(1, 2)],
      spotPicks(12, 1, 5, false),
    );
    expect(blocks.map((b) => b.players.map((p) => p.valueRank))).toEqual([[1], [2, 3]]);
  });

  it("lists players with no usual pick last, under one heading", () => {
    const many = [player(1, null), player(2, 0), player(3, 4)];
    const rest = Array.from({ length: BLOCK + 1 }, (_, i) => player(i + 4, null));
    const blocks = orderBlocks([...many, ...rest], []);
    expect(blocks[0]?.players.map((p) => p.valueRank)).toEqual([3]);
    expect(blocks.map((b) => b.unranked)).toEqual([false, true, false]);
    expect(usualPick(player(2, 0))).toBeNull();
  });

  it("cuts a long stretch into blocks no longer than a screen can leave unlaid", () => {
    const blocks = orderBlocks(players(BLOCK * 3 + 1), []);
    expect(blocks.map((b) => b.players.length)).toEqual([BLOCK, BLOCK, BLOCK, 1]);
  });
});
