import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { AgainstList } from "../src/practice/Against";
import { Spent } from "../src/practice/Finished";
import { DEFAULT_SETTINGS, type PracticePick } from "../src/practice/load";
import { againstPlan, planKey } from "../src/practice/planned";

const bought = (name: string, position: string, price: number, kept = false): PracticePick => ({
  isYou: true,
  kept,
  name,
  nflTeam: null,
  pickNo: 1,
  playerId: name,
  position,
  price,
  round: 1,
  team: "You",
});

const planOf = (money: number, dollars: Record<string, number>) => ({
  money,
  spots: Object.entries(dollars).map(([id, d]) => ({ id, dollars: d, players: [] })),
});
const PLAN = planOf(200, { RB1: 40, RB2: 22, WR1: 50, FLEX1: 20, BN1: 1, K1: 1 });
const MINE = [
  bought("Cheap Back", "RB", 6),
  bought("Back One", "RB", 50),
  bought("Back Two", "RB", 31),
  bought("Catcher", "WR", 44),
  bought("Boot", "K", 1),
];
const settings = { ...DEFAULT_SETTINGS, draftType: "auction" as const };

describe("planned against spent", () => {
  afterEach(cleanup);

  it("seats the dearest first: their own spot, then a flex, then the bench", () => {
    const lines = againstPlan(PLAN, 200, MINE);
    expect(lines?.map((l) => [l.on, l.planned, l.spent])).toEqual([
      ["running backs", 62, 81],
      ["receivers", 50, 44],
      ["flex spots", 20, 6],
      ["kickers", 1, 1],
      ["the bench", 1, 0],
    ]);
  });

  it("goes by the league's own plan, and keeps its shares for other money", () => {
    expect(planKey(settings)).toBe("none");
    expect(planKey({ ...settings, sleeperLeague: "123" })).toBe("sleeper:123");
    expect(planKey({ ...settings, espnLeague: "9" })).toBe("espn:9");
    expect(againstPlan(PLAN, 400, MINE)?.[0]).toEqual({
      on: "running backs",
      planned: 124,
      spent: 81,
    });
  });

  it("leaves a kept player and his spot out of both", () => {
    const plan = planOf(300, { RB1: 40, RB2: 22, WR1: 100, WR2: 50, K1: 1 });
    const mine = [...MINE, bought("Kept Catcher", "WR", 100, true)];
    expect(againstPlan(plan, 300, mine)?.[1]).toEqual({ on: "receivers", planned: 50, spent: 44 });
  });

  it("says nothing without dollars planned", () => {
    expect(againstPlan(null, 200, MINE)).toBeNull();
    expect(againstPlan({ spots: PLAN.spots }, 200, MINE)).toBeNull();
    expect(againstPlan(planOf(200, {}), 200, MINE)).toBeNull();
  });

  it("is written under where the money went", () => {
    const auction = {
      block: null,
      budget: 200,
      budgetLeft: 68,
      lastSale: null,
      maxBid: 1,
      phase: null,
      spotsLeft: 0,
    };
    render(
      <Spent
        auction={auction}
        mine={MINE}
        against={<AgainstList lines={againstPlan(PLAN, 200, MINE) ?? []} />}
      />,
    );
    const list = screen.getByRole("list", { name: "Against your plan" });
    expect(list.textContent).toContain("Planned $62 on running backs, spent $81");
  });
});
