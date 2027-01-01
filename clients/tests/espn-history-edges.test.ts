/** Edges of what is read from an ESPN league's season (`core/espn-history.ts`). */
import { describe, expect, it } from "vitest";

import { parseBracket, parsePairings, parseTransactions } from "../src/core/espn-history";

const match = (week: number) => ({
  matchupPeriodId: week,
  playoffTierType: "WINNERS_BRACKET",
  home: { teamId: 1 },
  away: { teamId: 2 },
});

describe("ESPN history's edges", () => {
  it("takes no pairing from week 0", () => {
    const pairings = parsePairings({ schedule: [match(0), match(1)] });
    expect(pairings.map((p) => p.week)).toEqual([1]);
  });

  it("takes no bracket game from week 0", () => {
    const bracket = parseBracket({ schedule: [match(0), match(1)] });
    expect(bracket.map((g) => g.week)).toEqual([1]);
  });

  it.each(["playerId", "fromTeamId", "toTeamId"])("leaves out a move with no %s", (missing) => {
    const whole = { type: "ADD", playerId: 900001, fromTeamId: 0, toTeamId: 2 };
    const broken = { ...whole, playerId: 900002, [missing]: undefined };
    const [transaction] = parseTransactions({
      transactions: [{ id: "made-up", items: [broken, whole] }],
    });
    expect(transaction?.items.map((item) => item.player)).toEqual([900001]);
  });
});
