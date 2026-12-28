import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { CardMoveOut, TransactionCard, WhatIfOut } from "../src/core/api.gen";
import { WhatIf } from "../src/league/WhatIf";
import { lineupFinding, lineupsOf } from "../src/league/whatif-lineups";
import { record } from "../src/league/whatif-standings";
import { changeLines } from "../src/league/WhatIfTrades";
import { WhatIfPage } from "../src/league/WhatIfPage";

afterEach(cleanup);

/** Week 1: team 1 lost 90-100 to team 2, with 110 on its roster; team 2 could have had 120. */
function card(more: { mine?: number; bestBall?: boolean } = {}): TransactionCard {
  const team = (id: number, weeks: [number, number, number][]) => ({
    team: id,
    weeks: weeks.map(([actual, best, opponent], i) => ({ week: i + 1, actual, best, opponent })),
  });
  return {
    luck: { weeks: [1], medianGame: false, teams: [] },
    regret: {
      opponentsKnown: true,
      bestBall: more.bestBall ?? false,
      teams: [team(1, [[90, 110, 2]]), team(2, [[100, 120, 1]])],
    },
    teamNames: { "1": "Aces", "2": "Bears" },
    ...(more.mine === undefined ? {} : { mine: more.mine }),
    moves: [],
    whatif: null,
  } as unknown as TransactionCard;
}

const mineRecord = (whose: "mine" | "all") => {
  const found = lineupsOf(card({ mine: 1 }), whose);
  return record(found!.now.find((r) => r.team === 1)!);
};

describe("the season with best lineups", () => {
  it("flips a week with my lineup, and flips it back with everyone's", () => {
    expect(mineRecord("mine")).toBe("1-0");
    expect(mineRecord("all")).toBe("0-1");
    const found = lineupsOf(card({ mine: 1 }), "mine")!;
    expect(found.flips).toEqual([{ week: 1, scored: 90, best: 110, against: 100, result: "W" }]);
    expect(lineupsOf(card({ mine: 1 }), "all")!.flips).toEqual([]);
  });

  it("says what it comes to", () => {
    const mine = card({ mine: 1 });
    expect(lineupFinding(mine, lineupsOf(mine, "mine")!, "mine")).toBe(
      "With your best lineup every week: 1-0, not 0-1.",
    );
    expect(lineupFinding(mine, lineupsOf(mine, "all")!, "all")).toContain("still be 0-1");
    expect(lineupFinding(card(), lineupsOf(card(), "all")!, "all")).toContain("same teams");
  });

  it("is a view of its own, but not in best ball", () => {
    render(<WhatIfPage card={card({ mine: 1 })} trades={<p>Trades</p>} />);
    fireEvent.click(screen.getByRole("button", { name: "Lineups" }));
    expect(screen.getByText("With your best lineup every week: 1-0, not 0-1.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Everyone's" }));
    expect(screen.getByRole("status").textContent).toContain("still be 0-1");
    cleanup();
    render(<WhatIfPage card={card({ bestBall: true })} trades={<p>Trades</p>} />);
    expect(screen.queryByRole("button", { name: "Lineups" })).toBeNull();
  });
});

describe("the trades", () => {
  const whatif: WhatIfOut = {
    teams: [1, 2],
    regularWeeks: 14,
    playoffTeams: null,
    trades: [
      {
        week: 1,
        sides: [
          { team: 1, gets: ["Star Back"], gives: ["Bad One"] },
          { team: 2, gets: ["Bad One"], gives: ["Star Back"] },
        ],
      },
    ],
    games: [{ week: 2, home: 1, away: 2, homeScore: 100, awayScore: 90 }],
    cells: [],
  };
  const side = (team: number, name: string) => ({
    team,
    gets: [name],
    getsPlayers: [{ name, playerId: `sleeper:${team}`, position: "RB", team: "KC" }],
  });
  const move = {
    kind: "trade",
    week: 1,
    sides: [side(1, "Star Back"), side(2, "Bad One")],
  } as unknown as CardMoveOut;

  it("shows the players with their pictures where the card has them", () => {
    render(<WhatIf whatif={whatif} names={{}} moves={[move]} />);
    expect(document.querySelectorAll(".otl-avatar")).toHaveLength(2);
    expect(screen.getByRole("checkbox", { name: "Week 1: Team 1 and Team 2" })).toBeTruthy();
  });

  it("shows names alone without a matching move", () => {
    render(<WhatIf whatif={whatif} names={{}} moves={[{ ...move, week: 3 }]} />);
    expect(document.querySelectorAll(".otl-avatar")).toHaveLength(0);
    expect(screen.getByText("Star Back")).toBeTruthy();
  });

  it("puts your own team first in what changed", () => {
    const impact = {
      changed: [
        { team: 2, wins: -1 },
        { team: 1, wins: 1 },
      ],
      playoffs: [{ team: 1, madeIt: true }],
    };
    expect(changeLines({}, impact, 1)).toEqual([
      "Team 1: +1 win, makes the playoffs because of it",
      "Team 2: -1 win",
    ]);
  });
});
