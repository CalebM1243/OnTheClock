import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { PlayoffOdds } from "../src/core/api.gen";
import { finishLine, finishOf, type Finish } from "../src/league/finish";
import { Recap } from "../src/league/Recap";
import { buildAwards, recapText, type RecapInput } from "../src/league/recap";

const team = (
  number: number,
  state: "in" | "out" | "champion",
  outRound: string | null = null,
) => ({
  team: number,
  state,
  outRound,
});

const odds = (teams: ReturnType<typeof team>[], mine: number | null): PlayoffOdds =>
  ({
    teamNames: { "1": "Little Lambs", "2": "Gridiron Gang" },
    mine,
    bracket: { round: "done", teams },
  }) as unknown as PlayoffOdds;

const OVER = [team(1, "champion"), team(2, "out", "final"), team(3, "out")];

afterEach(cleanup);

describe("how the league ended (#1320)", () => {
  it("says you won", () => {
    const finish = finishOf(odds(OVER, 1)) as Finish;
    expect(finish.champion).toEqual({ team: 1, name: "Little Lambs" });
    expect(finishLine(finish)).toBe("You won the title");
  });

  it("says the round you went out in, or that you missed the playoffs", () => {
    expect(finishLine(finishOf(odds(OVER, 2)) as Finish)).toBe("You finished: out in the final");
    expect(finishLine(finishOf(odds(OVER, 3)) as Finish)).toBe("You finished: missed the playoffs");
  });

  it("names the champion alone when your team is not known", () => {
    const finish = finishOf(odds(OVER, null)) as Finish;
    expect(finish.mine).toBeNull();
    expect(finishLine(finish)).toBeNull();
  });

  it("has no champion while the season is going, or without a bracket", () => {
    expect(finishOf(odds([team(1, "in"), team(2, "in")], 1))).toBeNull();
    expect(finishOf({ bracket: null } as unknown as PlayoffOdds)).toBeNull();
  });
});

describe("the recap of a finished league", () => {
  const side = (number: number, gain: number) => ({
    team: number,
    gain,
    gets: ["A"],
    gives: ["B"],
  });
  const input: RecapInput = {
    transactions: {
      moves: [
        { kind: "trade", week: 4, winner: 1, swing: 10, sides: [side(1, 8), side(2, -8)] },
        { kind: "waiver", week: 5, winner: 2, swing: 6, sides: [side(2, 6)] },
      ],
      teams: [{ team: 1, total: 20, moves: 4 }],
    } as unknown as NonNullable<RecapInput["transactions"]>,
    teamName: (n) => (n === 1 ? "Little Lambs" : "Gridiron Gang"),
    bench: [{ team: "Little Lambs", teamNo: 1, pointsLeft: 90.5, winsCost: 2 }],
    luck: [
      { team: "Little Lambs", teamNo: 1, wins: 11, expectedWins: 8 },
      { team: "Gridiron Gang", teamNo: 2, wins: 3, expectedWins: 6 },
    ],
    draft: [
      { team: "Little Lambs", player: "C", round: 9, surplus: 50 },
      { team: "Gridiron Gang", player: "D", round: 1, surplus: -80 },
    ],
    finish: finishOf(odds(OVER, 2)),
    records: [
      { team: 1, wins: 11, losses: 3, ties: 0, pointsFor: 1682.4 },
      { team: 2, wins: 3, losses: 11, ties: 0, pointsFor: 1200 },
    ],
  };

  it("leads with the champion and your season, then all ten awards", () => {
    const ids = buildAwards(input).map((a) => a.id);
    expect(ids).toEqual([
      "champion",
      "your-season",
      "best-trade",
      "worst-trade",
      "best-pickup",
      "market",
      "busiest",
      "bench",
      "unluckiest",
      "luckiest",
      "steal",
      "bust",
    ]);
  });

  it("copies the champion first, in plain names", () => {
    const text = recapText(buildAwards(input));
    expect(text.split("\n")[2]).toBe(
      "Champion: Little Lambs (11-3) 1682.4 points in the regular season.",
    );
    expect(text).toContain("Your season: Out in the final (3-11)");
    expect(text).not.toContain("(you)");
  });

  it("shows the two cards", () => {
    render(<Recap input={input} />);
    expect(screen.getByText("Champion")).toBeTruthy();
    expect(screen.getByText("Out in the final")).toBeTruthy();
  });

  it("shows one card when the champion is you", () => {
    const awards = buildAwards({ ...input, finish: finishOf(odds(OVER, 1)) });
    expect(awards.map((a) => a.id).slice(0, 2)).toEqual(["champion", "best-trade"]);
    expect(awards[0]?.mine).toBe("Little Lambs");
  });

  it("keeps the expected wins small under the record", () => {
    const luckiest = buildAwards(input).find((a) => a.id === "luckiest");
    expect([luckiest?.stat, luckiest?.under]).toEqual(["11 wins", "earned 8.0"]);
    expect(recapText(buildAwards(input))).toContain("(11 wins, earned 8.0)");
  });
});
