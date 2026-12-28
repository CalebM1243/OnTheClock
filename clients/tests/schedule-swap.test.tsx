import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { TransactionCard } from "../src/core/api.gen";
import { schedulesFor, swapsOf, type Swaps } from "../src/league/schedule-swap";
import { recordText, swapFinding } from "../src/league/swap-words";
import { WhatIfPage } from "../src/league/WhatIfPage";

afterEach(cleanup);

/** Week 1: 1 beat 2 (100-90), 3 tied 4 (80-80). Week 2: 3 beat 1 (120-70), 2 beat 4
 * (95-60). Week 3: 4 beat 1 (111-110), 2 beat 3 (105-85). */
const GAMES: Readonly<Record<number, readonly (readonly [number, number])[]>> = {
  1: [
    [100, 2],
    [70, 3],
    [110, 4],
  ],
  2: [
    [90, 1],
    [95, 4],
    [105, 3],
  ],
  3: [
    [80, 4],
    [120, 1],
    [85, 2],
  ],
  4: [
    [80, 3],
    [60, 2],
    [111, 1],
  ],
};

function card(
  more: {
    readonly median?: boolean;
    readonly known?: boolean;
    readonly byes?: boolean;
    readonly mine?: number;
  } = {},
): TransactionCard {
  const teams = Object.entries(GAMES).map(([team, games]) => ({
    team: Number(team),
    weeks: games.map(([actual, opponent], i) => ({
      week: i + 1,
      actual,
      opponent: more.byes === true && i === 2 && Number(team) > 2 ? null : opponent,
    })),
  }));
  return {
    luck: { weeks: [1, 2, 3], medianGame: more.median ?? false, teams: [] },
    regret: { opponentsKnown: more.known ?? true, teams, blunders: [], weeks: 3 },
    teamNames: { "1": "Aces", "2": "Bears", "3": "Cubs", "4": "Dogs" },
    ...(more.mine === undefined ? {} : { mine: more.mine }),
    moves: [],
    whatif: null,
  } as unknown as TransactionCard;
}

const swaps = (more?: Parameters<typeof card>[0]): Swaps => {
  const found = swapsOf(card(more));
  if (found === null) throw new Error("no table");
  return found;
};

const row = (found: Swaps, team: number) =>
  [1, 2, 3, 4].map((owner) => recordText(found.records.get(team)!.get(owner)!));

describe("records with another team's schedule", () => {
  it("are worked from each team's score and the other's opponents", () => {
    // Under 2's schedule, week 1 is a game against 2 itself, so team 1 plays 2.
    expect(row(swaps(), 1)).toEqual(["1-2", "3-0", "2-1", "1-2"]);
  });

  it("keep what happened on the diagonal, ties and all", () => {
    const found = swaps();
    expect([1, 2, 3, 4].map((t) => recordText(found.records.get(t)!.get(t)!))).toEqual([
      "1-2",
      "2-1",
      "1-1-1",
      "1-1-1",
    ]);
  });

  it("add the game against the median, the same under any schedule", () => {
    // Medians of the weeks: 85, 82.5, 107.5. Team 1 beats it in weeks 1 and 3.
    expect(row(swaps({ median: true }), 1)).toEqual(["3-3", "5-1", "4-2", "3-3"]);
  });

  it("count a week the other team had no game for nobody", () => {
    const found = swaps({ byes: true });
    expect(recordText(found.records.get(1)!.get(3)!)).toBe("1-1");
    expect(found.uneven).toBe(true);
  });

  it("are not there without opponents", () => {
    expect(swapsOf(card({ known: false }))).toBeNull();
  });

  it("are listed the best first", () => {
    expect(schedulesFor(swaps(), 1).map((s) => s.owner)).toEqual([2, 3, 1, 4]);
  });
});

describe("the finding", () => {
  it("says your best and worst schedule", () => {
    const names = card().teamNames;
    expect(swapFinding(swaps(), 1, names).first).toBe(
      "With Bears's schedule you would be 3-0, not 1-2.",
    );
    expect(swapFinding(swaps(), 2, names).then).toMatch(/^Your worst would have been/);
  });

  it("without a team of your own says who would gain most", () => {
    expect(swapFinding(swaps(), null, card().teamNames).first).toBe(
      "Aces would gain the most: 3-0 with Bears's schedule, not 1-2.",
    );
  });
});

describe("the page", () => {
  const trades = <p>The trades page</p>;

  it("opens on the schedules when there are no trades, and switches", () => {
    render(<WhatIfPage card={card({ mine: 1 })} trades={trades} />);
    expect(screen.getByRole("heading", { name: /another team's schedule/ })).toBeTruthy();
    const yours = screen.getByRole("region", { name: "Your record with each schedule" });
    expect(within(yours).getByText("Your own schedule")).toBeTruthy();
    expect(screen.getByRole("table")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Trades" }));
    expect(screen.getByText("The trades page")).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("opens on the trades where there is something to undo", () => {
    render(<WhatIfPage card={{ ...card(), whatif: {} as never }} trades={trades} />);
    expect(screen.getByText("The trades page")).toBeTruthy();
  });

  it("is the trades page alone without opponents", () => {
    render(<WhatIfPage card={card({ known: false })} trades={trades} />);
    expect(screen.queryByRole("button")).toBeNull();
  });
});
