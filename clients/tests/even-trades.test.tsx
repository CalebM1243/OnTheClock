/** Issue #2467: an even trade is nobody's worst trade, and both pages show one share. */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { TransactionCard } from "../src/core/api.gen";
import { Profiles } from "../src/league/Profiles";
import { efficiency } from "../src/league/Regret";
import { leaderboard } from "../src/league/insights";
import { buildAwards, recapText } from "../src/league/recap-text";

afterEach(cleanup);

const side = (team: number, gain: number) => ({
  team,
  gets: ["X"],
  gives: ["Y"],
  gain,
  weeks: 5,
  firstWeek: null,
  getsPlayers: [],
  givesPlayers: [],
  trail: [],
  trailWeeks: [],
});

/** Team 1 is ahead of team 2 by `gap`; team 2 is that far behind nothing. */
const trade = (gap: number) => ({
  kind: "trade" as const,
  week: 6,
  winner: 1,
  swing: gap,
  sides: [side(1, 0), side(2, -gap)],
});

const card = (moves: TransactionCard["moves"]): TransactionCard => ({
  whatif: null,
  luck: null,
  regret: null,
  weeksGraded: 6,
  readAt: null,
  teamNames: {},
  profiles: [],
  teams: [
    { team: 1, trades: 0, waivers: 0, total: 0, moves: 1 },
    { team: 2, trades: -5, waivers: 0, total: -5, moves: 1 },
  ],
  moves,
});

const awards = (moves: TransactionCard["moves"]) => buildAwards({ transactions: card(moves) });

describe("an even trade", () => {
  it("names nobody worst and is no gap under 5 points", () => {
    const even = [trade(4.9)];
    expect(leaderboard(card(even))).toMatchObject({ worstTrader: null, biggestTrade: null });
    expect(awards(even).map((a) => a.id)).not.toContain("worst-trade");
    expect(recapText(awards(even))).not.toContain("Worst trade");
  });

  it("counts from 5 points, however many weeks have passed", () => {
    const clear = [trade(5)];
    expect(leaderboard(card(clear)).worstTrader).toEqual({ team: 2, points: -5 });
    expect(leaderboard(card(clear)).biggestTrade).not.toBeNull();
    expect(recapText(awards(clear))).toContain("Worst trade");
  });

  it("leaves a season without trades as it was", () => {
    expect(leaderboard(card([]))).toMatchObject({ worstTrader: null, biggestTrade: null });
    expect(awards([])).toEqual([]);
  });
});

describe("the share of the best lineup", () => {
  it("is the same on Managers as on Lineup regret", () => {
    // 85.45% rounds to 85; the server's three places make it 0.855, which rounds to 86.
    const points = { team: 1, actual: 1709, best: 2000 };
    render(
      <Profiles
        profiles={[
          {
            team: 1,
            trades: 0,
            tradeNet: 0,
            pickups: 0,
            pickupHits: 0,
            hitRate: null,
            dropRegret: null,
            lineupEfficiency: 0.855,
            benchPoints: 291,
            weeks: 6,
            badges: [],
          },
        ]}
        regret={[points]}
        label={() => "Team One"}
      />,
    );
    expect(efficiency(points)).toBe(85);
    expect(screen.getByRole("table").textContent).toContain("85%");
    expect(screen.getByRole("table").textContent).not.toContain("86%");
  });
});
