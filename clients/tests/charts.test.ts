import { describe, expect, it } from "vitest";

import { niceTicks, tickText } from "../src/league/chartkit";
import type {
  PlayoffOdds,
  PowerRankings,
  PowerTeamOut,
  SeasonDraftTeam,
} from "../src/core/api.gen";
import { movesHeadline, signed } from "../src/league/Charts";
import { draftHeadline } from "../src/league/DraftVsReality";
import { oddsHeadline } from "../src/league/PlayoffOdds";
import { powerHeadline } from "../src/league/PowerRankings";
import { barFraction, labelReserve } from "../src/league/DivergingBars";

describe("niceTicks", () => {
  it("picks round steps and includes zero", () => {
    expect(niceTicks(-490, 5452, 4)).toEqual([0, 2000, 4000]);
    expect(niceTicks(-9.5, 9.5, 4)).toEqual([-5, 0, 5]);
    expect(niceTicks(0, 1, 4)).toEqual([0, 0.5, 1]);
  });

  it("copes with a flat range", () => {
    expect(niceTicks(3, 3)).toEqual([3]);
  });
});

describe("tickText", () => {
  it("writes whole numbers with thousands separators", () => {
    expect(tickText(5452)).toBe("5,452");
    expect(tickText(-2000)).toBe("-2,000");
  });
});

describe("barFraction", () => {
  it("scales to the biggest value, either side of zero", () => {
    expect(barFraction(50, 100)).toBe(0.5);
    expect(barFraction(-100, 100)).toBe(1);
    expect(barFraction(0, 100)).toBe(0);
  });
  it("never exceeds the full length", () => {
    expect(barFraction(150, 100)).toBe(1);
  });
});

describe("signed", () => {
  it("never writes a signed zero", () => {
    expect(signed(-0.04)).toBe("0.0");
    expect(signed(0.04)).toBe("0.0");
    expect(signed(-0.06)).toBe("\u22120.1");
    expect(signed(1234.5)).toBe("+1234.5");
  });
});

describe("labelReserve", () => {
  it("grows with the longest label", () => {
    expect(labelReserve(["+1.0", "-1234.5"])).toBeGreaterThan(labelReserve(["+1.0"]));
    expect(labelReserve(["+1234.5"])).toBeCloseTo(7 * 0.62 + 0.8);
    expect(labelReserve([])).toBeCloseTo(3 * 0.62 + 0.8);
  });
});

describe("headlines say what the chart shows", () => {
  const name = (t: number): string => `Team ${t}`;

  it("moves: best and worst, or nothing", () => {
    const rows = [
      { team: 2, total: 12.34 },
      { team: 5, total: -3 },
    ];
    expect(movesHeadline(rows, name)).toBe("Team 2 gained 12.3 points from moves; Team 5 lost 3.0");
    expect(movesHeadline([{ team: 1, total: 0 }], name)).toContain("needle");
    expect(movesHeadline([], name)).toContain("needle");
  });

  it("draft grades: best and worst team", () => {
    const team = (t: number, over: number) => ({ team: t, over }) as SeasonDraftTeam;
    expect(draftHeadline([team(1, 40), team(2, -10)], name)).toBe(
      "Team 1 drafted best (+40.0 points over expected); Team 2 worst (-10.0)",
    );
    expect(draftHeadline([team(1, 40)], name)).toBe("Draft grades");
  });

  it("odds: how the team's chances moved", () => {
    const odds = {
      mine: 1,
      teams: [
        { team: 1, playoffs: [0.5, 0.73], title: [0.1, 0.2] },
        { team: 2, playoffs: [0.5, 0.9], title: [0.1, 0.4] },
      ],
    } as unknown as PlayoffOdds;
    expect(oddsHeadline(odds, "playoffs", null)).toBe(
      "Team 1's playoff chances went from 50% to 73%",
    );
    expect(oddsHeadline(odds, "title", 2)).toBe("Team 2's title chances went from 10% to 40%");
    expect(oddsHeadline({ ...odds, mine: null }, "playoffs", null)).toBe(
      "Team 2 has the best playoff chances now (90%)",
    );
  });
});

describe("powerHeadline", () => {
  const team = (t: number, movement: number) =>
    ({ team: t, name: `T${t}`, movement }) as PowerTeamOut;
  it("names the leader and a big climber", () => {
    const power = { teams: [team(1, 0), team(2, 0), team(3, 3)] } as unknown as PowerRankings;
    expect(powerHeadline(power)).toBe("T1 lead the league; T3 climbed 3 places");
    expect(powerHeadline({ teams: [team(1, 5)] } as unknown as PowerRankings)).toBe(
      "T1 lead the league",
    );
  });
});
